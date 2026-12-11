"""Conservative, opt-in low battery shutdown watchdog.

Independent of camera ownership, dashboard, and BLE drivers.
This command does NOT power off unless explicitly passed --execute.
The packaged systemd unit is disabled by default. Validate on a test rig first.
"""
import argparse
from datetime import datetime, timezone
import json
import logging
import math
import os
from pathlib import Path
import subprocess
import time

from polstation.storage.manifests import write_json

LOG = logging.getLogger(__name__)


def read_voltage(path, now, max_age=150):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        stamp = datetime.fromisoformat(data["sampled_at_utc"].replace("Z", "+00:00"))
        age = (now - stamp).total_seconds()
        values = data["measurements"]
        voltage = values.get("voltage")
        current = values.get("current")
        if (data.get("state") != "live" or stamp.tzinfo is None
                or not 0 <= age <= max_age
                or type(voltage) not in (int, float) or not math.isfinite(voltage)
                or not 8 <= voltage <= 16
                or type(current) not in (int, float) or not math.isfinite(current)):
            return None
        return {"voltage": voltage, "current": current, "timestamp": stamp}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


class ShutdownDecision:
    """Require distinct, fresh, consecutive low-voltage samples over >=180 s."""

    def __init__(self, threshold=12.1, confirmation_seconds=180):
        self.threshold = threshold
        self.confirmation_seconds = confirmation_seconds
        self.first_low = None
        self.last_sample = None
        self.count = 0

    def evaluate(self, shunt, fogstar, now):
        if shunt is None:
            self.reset()
            return "shunt_unavailable"
        stamp = shunt["timestamp"]
        if self.last_sample is not None and stamp <= self.last_sample:
            return "waiting_for_new_sample"
        if self.last_sample is not None and (stamp - self.last_sample).total_seconds() > 125:
            self.reset()
        self.last_sample = stamp
        # A low terminal voltage during actual charging is not a shutdown trigger.
        if shunt["voltage"] > self.threshold or shunt["current"] >= 0:
            self.reset()
            return "normal"
        # If both instruments are fresh, reject a large discrepancy.
        if fogstar is not None and abs(fogstar["voltage"] - shunt["voltage"]) > 0.25:
            self.reset()
            return "voltage_disagreement"
        if self.first_low is None:
            self.first_low = stamp
        self.count += 1
        duration = (stamp - self.first_low).total_seconds()
        return "shutdown" if self.count >= 3 and duration >= self.confirmation_seconds else "low_pending"

    def reset(self):
        self.first_low = None
        self.last_sample = None
        self.count = 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--state-root", type=Path, required=True)
    p.add_argument("--threshold", type=float, default=12.1)
    p.add_argument("--confirmation-seconds", type=int, default=180)
    p.add_argument("--interval", type=int, default=30)
    p.add_argument("--execute", action="store_true",
                   help="ACTUALLY power off Linux after confirmed low voltage")
    p.add_argument("--once", action="store_true", help="One read-only evaluation")
    args = p.parse_args(argv)
    if not 11.5 <= args.threshold <= 12.5:
        p.error("threshold must be between 11.5 and 12.5 V")
    if args.confirmation_seconds < 120 or not 10 <= args.interval <= 60:
        p.error("confirmation must be >=120 s; interval 10-60 s")
    if args.execute and args.once:
        p.error("cannot use --execute with --once")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    root = args.state_root / "power"
    shunt_path = root / "victron/smartshunt-latest.json"
    fogstar_path = root / "fogstar/latest.json"
    decision = ShutdownDecision(args.threshold, args.confirmation_seconds)
    while True:
        now = datetime.now(timezone.utc)
        shunt = read_voltage(shunt_path, now)
        fogstar = read_voltage(fogstar_path, now)
        result = decision.evaluate(shunt, fogstar, now)
        status = {
            "schema_version": 1, "updated_at_utc": now.isoformat(),
            "state": result, "armed": args.execute,
            "shutdown_threshold_v": args.threshold,
            "confirmation_seconds": args.confirmation_seconds,
            "consecutive_low_samples": decision.count,
            "smartshunt_voltage_v": shunt["voltage"] if shunt else None,
            "fogstar_voltage_v": fogstar["voltage"] if fogstar else None,
        }
        write_json(root / "low-voltage-monitor-latest.json", status, replace=True, mode=0o640)
        LOG.info("low-voltage monitor %s shunt=%s fogstar=%s execute=%s",
                 result, shunt["voltage"] if shunt else None,
                 fogstar["voltage"] if fogstar else None, args.execute)
        if result == "shutdown":
            event = {
                "schema_version": 1, "event": "low_voltage_shutdown",
                "recorded_at_utc": now.isoformat(), "threshold_v": args.threshold,
                "shunt_voltage_v": shunt["voltage"],
                "fogstar_voltage_v": fogstar["voltage"] if fogstar else None,
                "dry_run": not args.execute,
            }
            event_path = root / "low-voltage-shutdown-event.json"
            write_json(event_path, event, replace=True, mode=0o640)
            if args.execute:
                LOG.critical("Confirmed low battery; initiating graceful systemd poweroff")
                subprocess.run(["/usr/bin/systemctl", "poweroff"], check=True)
                return 0
            LOG.warning("DRY RUN: shutdown criteria reached; system remains powered")
            decision.reset()
        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
