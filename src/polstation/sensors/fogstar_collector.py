"""Read-only Fogstar BLE polling for commissioning; never controls battery power.

Every 60 seconds attempt an authenticated BMS read, writing a bounded atomic
latest-state JSON and UTC daily JSONL history. Neither is a safety signal.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat
import sys
import time

from polstation.sensors.fogstar_diagnostic import query_once
from polstation.storage.manifests import write_json


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def read_secret(path):
    """Load an ASCII BMS application secret, never echoing it to a log."""
    p = Path(path)
    details = p.lstat()
    if not stat.S_ISREG(details.st_mode) or details.st_mode & 0o077:
        raise ValueError("Secret must be a regular file with mode 0600 or stricter")
    secret = p.read_text(encoding="ascii").strip()
    if not 1 <= len(secret) <= 32 or not secret.isascii():
        raise ValueError("Secret must be 1-32 ASCII characters")
    return secret


def normalize(value):
    """Convert upstream measurements into durable, JSON-compatible values."""
    if isinstance(value, dict):
        return {str(k): normalize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [normalize(v) for v in value]
    if type(value) in (str, int, float, bool) or value is None:
        return value
    # aiobmsble 0.33 TempSensor holds numeric value and kind.
    if hasattr(value, "value") and hasattr(value, "kind"):
        return {"value_c": float(value.value), "kind": str(value.kind)}
    return str(value)


def record(state, sample=None, error=None):
    now = utc_now()
    return {
        "schema_version": 1,
        "source": "fogstar_ble",
        "state": state,
        "updated_at_utc": now,
        "sampled_at_utc": sample.get("sampled_at_utc") if sample else None,
        "measurements": normalize(sample["measurements"]) if sample else {},
        "error_type": error,
        "safety_critical": False,
    }


def publish(latest_path, history_dir, entry):
    """Write latest-state atomically, then append one record to daily JSONL.

    Append-only history is intentionally distinct from observation/image data.
    """
    latest_path = Path(latest_path)
    history_dir = Path(history_dir)
    latest_path.parent.mkdir(parents=True, exist_ok=True)
    history_dir.mkdir(parents=True, exist_ok=True)
    write_json(latest_path, entry, replace=True, mode=0o640)
    day = entry["updated_at_utc"][:10]
    history_path = history_dir / f"fogstar-{day}.jsonl"
    payload = json.dumps(entry, sort_keys=True, allow_nan=False) + "\n"
    with history_path.open("a", encoding="utf-8") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())


async def poll(address, secret, latest_path, history_dir, *,
               interval=60.0, scan_seconds=15.0, cycles=None, sample_fn=query_once,
               sleep_fn=asyncio.sleep, clock=time.monotonic):
    """One scan/read attempt per interval; failure clears latest measurements.

    Reconnect is implicit: query_once opens and closes its BLE session each cycle.
    A fresh query is scheduled on a monotonic clock, without overlapping reads.
    """
    publish(latest_path, history_dir, record("starting"))
    attempts = 0
    while cycles is None or attempts < cycles:
        started = clock()
        try:
            sample = await sample_fn(address, timeout=scan_seconds, secret=secret)
            measurements = sample.get("measurements", {})
            if not {"voltage", "battery_level", "current"}.issubset(measurements):
                raise ValueError("incomplete telemetry")
            entry = record("live", sample=sample)
        except Exception as exc:
            # Do not store exception strings: they could include local credentials.
            entry = record("unavailable", error=type(exc).__name__)
        publish(latest_path, history_dir, entry)
        attempts += 1
        if cycles is None or attempts < cycles:
            await sleep_fn(max(0.0, interval - (clock() - started)))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only Fogstar BMS collector (default: 60 s)")
    parser.add_argument("--address", required=True)
    parser.add_argument("--secret-file", required=True, type=Path)
    parser.add_argument("--latest", required=True, type=Path)
    parser.add_argument("--history-dir", required=True, type=Path)
    parser.add_argument("--interval", type=float, default=60.0)
    parser.add_argument("--scan-seconds", type=float, default=15.0)
    parser.add_argument("--cycles", type=int, help="Limit polls for commissioning tests")
    args = parser.parse_args(argv)
    if not 10 <= args.interval <= 3600:
        parser.error("--interval must be 10–3600 seconds")
    if not 1 <= args.scan_seconds <= 60:
        parser.error("--scan-seconds must be 1–60 seconds")
    if args.cycles is not None and args.cycles < 1:
        parser.error("--cycles must be positive")
    try:
        secret = read_secret(args.secret_file)
        asyncio.run(poll(args.address, secret, args.latest, args.history_dir,
                         interval=args.interval, scan_seconds=args.scan_seconds,
                         cycles=args.cycles))
    except (OSError, ValueError) as exc:
        print(f"Collector configuration/storage failure ({type(exc).__name__})", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
