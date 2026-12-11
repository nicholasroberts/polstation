"""Hardware-independent checks for source freshness, gaps and history."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from polstation.web.power import snapshot, history
from polstation.sensors.victron_collector import serialize, entry, publish, decoded_measurements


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

    def test_batteryprotect_live_and_history(self):
        values = {"input_voltage": 13.25, "output_voltage": 13.25,
                  "output_state": "ON", "device_state": "ACTIVE",
                  "alarm_reason": "NO_ALARM", "warning_reason": "NO_ALARM"}
        self.put("victron/batteryprotect-latest.json", self.record(values))
        item = snapshot(self.root, self.now)
        self.assertEqual(item["sources"]["batteryprotect"]["state"], "live")
        self.assertEqual(item["summary"]["batteryprotect_output_state"], "ON")
        self.assertEqual(item["summary"]["batteryprotect_alarm"], "NO_ALARM")
        folder = self.root / "power/victron/history"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"batteryprotect-{self.now.date()}.jsonl").write_text(
            json.dumps(self.record(values)) + "\\n")
        rows = history(self.root, self.now)["series"]["batteryprotect"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["output_state"], "ON")

    def test_missing_batteryprotect_never_fakes_output_state(self):
        item = snapshot(self.root, self.now)
        self.assertEqual(item["sources"]["batteryprotect"]["state"], "unavailable")
        self.assertIsNone(item["summary"]["batteryprotect_output_state"])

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

    def test_batteryprotect_getters_and_enum_serialization(self):
        from enum import Enum

        class Output(Enum):
            ON = 1

        class BatteryProtect:
            def get_model_name(self): return "Smart BatteryProtect 12/24V-65A"
            def get_input_voltage(self): return 13.26
            def get_output_voltage(self): return 13.25
            def get_output_state(self): return Output.ON
            def get_device_state(self): return Output.ON
            def get_alarm_reason(self): return "NO_ALARM"
            def get_warning_reason(self): return "NO_ALARM"
            def get_off_reason(self): return "NO_REASON"
            def get_error_code(self): return "NO_ERROR"

        values = decoded_measurements("batteryprotect", BatteryProtect())
        self.assertEqual(values["input_voltage"], 13.26)
        self.assertEqual(values["output_state"], "ON")
        self.assertEqual(values["alarm_reason"], "NO_ALARM")

    def test_batteryprotect_history_and_latest_are_separate(self):
        publish(self.root, "batteryprotect", entry(
            "batteryprotect", "live",
            {"input_voltage": 13.26, "output_state": "ON"}))
        latest = self.root / "power/victron/batteryprotect-latest.json"
        self.assertTrue(latest.is_file())
        self.assertEqual(json.loads(latest.read_text())["measurements"]["output_state"], "ON")
        self.assertEqual(len(list((self.root / "power/victron/history").glob(
            "batteryprotect-*.jsonl"))), 1)

    def test_victron_unavailable_entry_clears_values(self):
        result = entry("smartshunt", "unavailable", error_type="NoAdvertisement")
        self.assertEqual(result["measurements"], {})
        self.assertFalse(result["safety_critical"])


if __name__ == "__main__":
    unittest.main()
