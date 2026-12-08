"""Hardware-independent checks for source freshness, gaps and history."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from polstation.web.power import snapshot, history
from polstation.sensors.victron_collector import serialize, entry, publish


class PowerReadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.now = datetime.now(timezone.utc)

    def put(self, relative, item):
        path = self.root / "power" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(item) + "\n", encoding="utf-8")

    def record(self, measurements, when=None, state="live"):
        return {"state": state,
                "sampled_at_utc": (when or self.now).isoformat(),
                "updated_at_utc": (when or self.now).isoformat(),
                "measurements": measurements, "error_type": None}

    def test_missing_sources_are_explicitly_unavailable(self):
        result = snapshot(self.root, self.now)
        self.assertIsNone(result["summary"]["soc_percent"])
        self.assertTrue(all(value["state"] == "unavailable" for value in result["sources"].values()))

    def test_live_shunt_voltage_current_soc_and_mppt(self):
        self.put("victron/smartshunt-latest.json",
                 self.record({"soc": 91.9, "voltage": 13.3, "current": -.95, "remaining_mins": 9209}))
        self.put("victron/smartsolar-latest.json",
                 self.record({"solar_power": 150, "battery_charging_current": 10, "charge_state": "BULK"}))
        result = snapshot(self.root, self.now)
        self.assertAlmostEqual(result["summary"]["net_battery_power_w"], -12.635, delta=0.02)
        self.assertEqual(result["summary"]["soc_percent"], 91.9)
        self.assertEqual(result["summary"]["solar_power_w"], 150)
        self.assertEqual(result["summary"]["charging_state"], "BULK")

    def test_old_live_file_is_stale_without_leaking_readings(self):
        self.put("victron/smartshunt-latest.json",
                 self.record({"soc": 90}, self.now - timedelta(minutes=10)))
        result = snapshot(self.root, self.now)
        self.assertEqual(result["sources"]["smartshunt"]["state"], "stale")
        self.assertEqual(result["sources"]["smartshunt"]["values"], {})
        self.assertIsNone(result["summary"]["soc_percent"])

    def test_unavailable_does_not_become_zero(self):
        self.put("victron/smartshunt-latest.json",
                 self.record({"soc": 91.9}, state="unavailable"))
        result = snapshot(self.root, self.now)
        self.assertIsNone(result["summary"]["soc_percent"])

    def test_history_preserves_failure_gap(self):
        today = self.now.date().isoformat()
        p = self.root / f"power/victron/history/smartshunt-{today}.jsonl"
        p.parent.mkdir(parents=True)
        live = self.record({"soc": 92, "voltage": 13.3, "current": -1})
        lost = self.record({}, state="unavailable")
        p.write_text(json.dumps(live)+"\n"+json.dumps(lost)+"\n")
        rows = history(self.root, self.now)["series"]["smartshunt"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["power_w"], -13.3)
        self.assertIsNone(rows[1]["soc"])

    def test_collector_writes_to_dashboard_power_path(self):
        publish(self.root, "smartshunt", entry("smartshunt", "starting"))
        self.assertTrue((self.root / "power/victron/smartshunt-latest.json").is_file())
        self.assertEqual(len(list((self.root / "power/victron/history").glob("smartshunt-*.jsonl"))), 1)

    def test_serialize_enum_and_nonfinite(self):
        from enum import Enum
        class State(Enum):
            BULK = 1
        self.assertEqual(serialize({"charge_state": State.BULK, "bad": float("nan")}),
                         {"charge_state": "BULK", "bad": None})

    def test_victron_unavailable_entry_clears_values(self):
        result = entry("smartshunt", "unavailable", error_type="NoAdvertisement")
        self.assertEqual(result["measurements"], {})
        self.assertFalse(result["safety_critical"])


if __name__ == "__main__":
    unittest.main()
