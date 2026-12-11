"""Read-only Victron Instant Readout collector: SmartShunt, SmartSolar, BatteryProtect.

No GATT connections or writes. Credentials remain local, mode 0600.
Records are independent of the web dashboard and the Fogstar BMS.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat
import time

from polstation.storage.manifests import write_json

COMPANY_ID = 0x02E1
DEVICES = ("smartshunt", "smartsolar", "batteryprotect")

BATTERYPROTECT_FIELDS = {
    "get_model_name": "model_name",
    "get_input_voltage": "input_voltage",
    "get_output_voltage": "output_voltage",
    "get_output_state": "output_state",
    "get_device_state": "device_state",
    "get_alarm_reason": "alarm_reason",
    "get_warning_reason": "warning_reason",
    "get_off_reason": "off_reason",
    "get_error_code": "error_code",
}


def decoded_measurements(name, decoded):
    """Use the BatteryProtect public API; retain existing shunt/solar fields."""
    if name == "batteryprotect":
        return {field: serialize(getattr(decoded, method)())
                for method, field in BATTERYPROTECT_FIELDS.items()}
    values = vars(decoded).get("_data", {})
    if not isinstance(values, dict) or not values:
        raise ValueError("empty decoded data")
    return serialize(values)



def now():
    return datetime.now(timezone.utc).isoformat()


def load_key(path):
    p = Path(path)
    mode = p.lstat().st_mode
    if not stat.S_ISREG(mode) or mode & 0o077:
        raise ValueError("BLE key must be a regular private file (0600)")
    value = p.read_text(encoding="ascii").strip()
    if len(value) != 32 or any(c not in "0123456789abcdefABCDEF" for c in value):
        raise ValueError("BLE key must contain 32 hex characters")
    return value


def serialize(value):
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, float):
        return value if __import__("math").isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): serialize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [serialize(v) for v in value]
    return str(getattr(value, "name", value))


def entry(name, state, measurements=None, error_type=None, sampled=None):
    return {
        "schema_version": 1, "source": "victron_ble", "device": name,
        "state": state, "updated_at_utc": now(),
        "sampled_at_utc": sampled, "measurements": serialize(measurements or {}),
        "error_type": error_type, "safety_critical": False,
    }


def publish(root, name, data):
    root = Path(root)
    folder = root / "power" / "victron"
    folder.mkdir(parents=True, exist_ok=True)
    write_json(folder / f"{name}-latest.json", data, replace=True, mode=0o640)
    history = folder / "history"
    history.mkdir(parents=True, exist_ok=True)
    path = history / f"{name}-{data['updated_at_utc'][:10]}.jsonl"
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(data, sort_keys=True, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


async def collect(addresses, keys, root, interval=60, stale_after=120, cycles=None):
    """One passive scanner. Persist at most one sample/device/interval.

    Record unavailable on a missed interval, with no last-value substitution.
    A concurrent active Fogstar connection may suppress some advertisements;
    missed periods are reported, never silently interpolated.
    """
    from bleak import BleakScanner
    from victron_ble.devices import detect_device_type

    names = tuple(name for name in DEVICES if name in keys)
    errors = {}
    pending = {}
    for name in names:
        publish(root, name, entry(name, "starting"))

    def callback(device, advertisement):
        name = addresses.get(device.address.upper())
        if name is None:
            return
        raw = advertisement.manufacturer_data.get(COMPANY_ID)
        if not raw or len(raw) < 8 or raw[0] != 0x10:
            return
        try:
            parser = detect_device_type(raw)
            if parser is None:
                raise ValueError("unsupported record")
            decoded = parser(keys[name]).parse(raw)
            pending[name] = (decoded_measurements(name, decoded), now())
            errors.pop(name, None)
        except Exception as exc:
            errors[name] = type(exc).__name__

    scan = BleakScanner(detection_callback=callback)
    async with scan:
        iteration = 0
        while cycles is None or iteration < cycles:
            await asyncio.sleep(interval)
            for name in names:
                data = pending.pop(name, None)
                if data is not None:
                    values, timestamp = data
                    publish(root, name, entry(name, "live", values, sampled=timestamp))
                else:
                    publish(root, name, entry(name, "unavailable",
                                              error_type=errors.pop(name, "NoAdvertisement")))
            iteration += 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="Passive read-only Victron telemetry collector")
    parser.add_argument("--smartshunt-address", required=True)
    parser.add_argument("--smartsolar-address", required=True)
    parser.add_argument("--batteryprotect-address", help="BatteryProtect BLE MAC (optional until configured)")
    parser.add_argument("--smartshunt-key-file", type=Path, required=True)
    parser.add_argument("--smartsolar-key-file", type=Path, required=True)
    parser.add_argument("--batteryprotect-key-file", type=Path, help="Private Instant Readout key file")
    parser.add_argument("--state-root", type=Path, required=True)
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--cycles", type=int, default=None)
    args = parser.parse_args(argv)
    if not 10 <= args.interval <= 3600 or args.cycles is not None and args.cycles < 1:
        parser.error("interval must be 10–3600 seconds and cycles positive")
    addresses = {
        args.smartshunt_address.upper(): "smartshunt",
        args.smartsolar_address.upper(): "smartsolar",
    }
    if bool(args.batteryprotect_address) != bool(args.batteryprotect_key_file):
        parser.error("BatteryProtect address and key file must be provided together")
    if args.batteryprotect_address:
        addresses[args.batteryprotect_address.upper()] = "batteryprotect"
    if len(addresses) != (3 if args.batteryprotect_address else 2):
        parser.error("device addresses must be distinct")
    keys = {
        "smartshunt": load_key(args.smartshunt_key_file),
        "smartsolar": load_key(args.smartsolar_key_file),
    }
    if args.batteryprotect_key_file:
        keys["batteryprotect"] = load_key(args.batteryprotect_key_file)
    try:
        asyncio.run(collect(addresses, keys, args.state_root, interval=args.interval,
                            cycles=args.cycles))
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
