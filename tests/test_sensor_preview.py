"""Verify bounded BME280 environmental snapshot publication."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from polstation.config import load_config
from polstation.sensors.preview import run_sensor_preview, sensor_snapshot


ROOT = Path(__file__).resolve().parents[1]


class SensorPreviewTests(unittest.TestCase):
    def test_snapshot_keeps_sensor_failures_explicit(self):
        config = load_config(ROOT / "config/default.yaml")

        def good(_settings):
            return {"temperature_c": 18.2}

        def bad(_settings):
            raise OSError("adapter disconnected")

        with patch("polstation.sensors.preview.logger"):
            snapshot = sensor_snapshot(config, {"bme280": bad})
        self.assertEqual(snapshot["sensors"]["bme280"]["state"], "unavailable")
        self.assertIn("adapter disconnected", snapshot["sensors"]["epever"]["error"])
        self.assertEqual(snapshot["sensors"]["epever"]["values"], {})

    def test_publisher_replaces_one_bounded_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            config = load_config(ROOT / "config/default.yaml")
            config["storage"]["data_root"] = str(Path(directory) / "data")
            config["storage"]["state_root"] = str(Path(directory) / "state")

            class StopAfterOne:
                stopped = False

                def is_set(self):
                    return self.stopped

                def wait(self, _seconds):
                    self.stopped = True

            samplers = {
                "bme280": lambda _: {"temperature_c": 18.2},
            }
            run_sensor_preview(config, StopAfterOne(), interval=0.01, samplers=samplers)
            path = Path(config["storage"]["state_root"]) / "sensor-preview.json"
            snapshot = json.loads(path.read_text())
            self.assertEqual(snapshot["mode"], "hardware-sensors")
            self.assertEqual(set(snapshot["sensors"]), {"bme280"})
            self.assertFalse(Path(config["storage"]["data_root"]).exists())


if __name__ == "__main__":
    unittest.main()
