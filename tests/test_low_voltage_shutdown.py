"""Read-only tests; must never call poweroff."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from polstation.sensors.low_voltage_shutdown import ShutdownDecision, read_voltage


class LowVoltageTests(unittest.TestCase):
    def test_three_minutes_continuous_low_discharge(self):
        d = ShutdownDecision()
        start = datetime(2026, 12, 11, tzinfo=timezone.utc)
        outcome = []
        for n in range(4):
            stamp = start + timedelta(seconds=60*n)
            s = {"voltage": 12.09, "current": -.95, "timestamp": stamp}
            outcome.append(d.evaluate(s, None, stamp))
        self.assertEqual(outcome, ["low_pending", "low_pending",
                                   "low_pending", "shutdown"])

    def test_repeated_same_sample_cannot_advance(self):
        d = ShutdownDecision()
        stamp = datetime.now(timezone.utc)
        s = {"voltage": 12, "current": -1, "timestamp": stamp}
        self.assertEqual(d.evaluate(s, None, stamp), "low_pending")
        for _ in range(30):
            self.assertEqual(d.evaluate(s, None, stamp), "waiting_for_new_sample")

    def test_stale_gap_or_recovery_resets(self):
        d = ShutdownDecision()
        stamp = datetime.now(timezone.utc)
        for i, voltage in enumerate([12.09, 12.09, 12.15, 12.09]):
            s = {"voltage": voltage, "current": -1,
                 "timestamp": stamp + timedelta(seconds=60*i)}
            self.assertNotEqual(d.evaluate(s, None, s["timestamp"]), "shutdown")
        s = {"voltage": 12.0, "current": -1,
             "timestamp": stamp + timedelta(seconds=600)}
        self.assertEqual(d.evaluate(s, None, s["timestamp"]), "low_pending")

    def test_charging_and_disagreement_block_shutdown(self):
        d = ShutdownDecision()
        stamp = datetime.now(timezone.utc)
        s = {"voltage": 12.0, "current": .2, "timestamp": stamp}
        self.assertEqual(d.evaluate(s, None, stamp), "normal")
        s["current"] = -1
        f = {"voltage": 13.0}
        self.assertEqual(d.evaluate(s, f, stamp), "voltage_disagreement")

    def test_stale_and_unavailable_are_not_zeros(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "latest.json"
            now = datetime.now(timezone.utc)
            def save(timestamp, state="live", voltage=12.0):
                p.write_text(json.dumps({"state": state,
                    "sampled_at_utc": timestamp.isoformat(),
                    "measurements": {"voltage": voltage, "current": -.9}}))
            save(now - timedelta(minutes=10))
            self.assertIsNone(read_voltage(p, now))
            save(now)
            self.assertEqual(read_voltage(p, now)["voltage"], 12.0)
            save(now, "unavailable")
            self.assertIsNone(read_voltage(p, now))
            save(now, voltage=0)
            self.assertIsNone(read_voltage(p, now))


if __name__ == "__main__":
    unittest.main()
