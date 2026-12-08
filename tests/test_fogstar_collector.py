"""Hardware-free 60-second Fogstar collector and persistence tests."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from polstation.sensors.fogstar_collector import normalize, poll, read_secret
from polstation.sensors.fogstar_collector import record


class FogstarCollectorTests(unittest.TestCase):
    def test_secret_permissions_and_no_echo(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "secret"
            p.write_text("test-secret\n")
            p.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "0600"):
                read_secret(p)
            p.chmod(0o600)
            self.assertEqual(read_secret(p), "test-secret")

    def test_normalize_typed_temperatures(self):
        class Temperature:
            value = 16.9
            kind = "cell"
        self.assertEqual(normalize({"temp_values": [Temperature()]}),
                         {"temp_values": [{"value_c": 16.9, "kind": "cell"}]})

    def test_failed_poll_drops_old_values_and_persists_history(self):
        attempts = 0
        sleeps = []
        async def fake_sample(address, *, timeout, secret):
            nonlocal attempts
            attempts += 1
            self.assertEqual(address, "address")
            self.assertEqual(secret, "secret")
            if attempts == 1:
                return {"sampled_at_utc": "2026-12-08T09:34:56+00:00",
                        "measurements": {"voltage": 13.3, "current": -0.84,
                                         "battery_level": 92}}
            raise TimeoutError("secret should not appear in logs")
        async def fake_sleep(seconds):
            sleeps.append(seconds)
        with tempfile.TemporaryDirectory() as d:
            latest = Path(d) / "state" / "latest.json"
            history = Path(d) / "history"
            asyncio.run(poll("address", "secret", latest, history,
                             cycles=2, sample_fn=fake_sample,
                             sleep_fn=fake_sleep, clock=lambda: 100))
            lines = []
            for path in history.glob("*.jsonl"):
                lines += [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual([entry["state"] for entry in lines],
                             ["starting", "live", "unavailable"])
            self.assertEqual(lines[1]["measurements"]["battery_level"], 92)
            self.assertEqual(lines[-1]["measurements"], {})
            self.assertEqual(lines[-1]["error_type"], "TimeoutError")
            self.assertIsNone(lines[-1]["sampled_at_utc"])
            self.assertEqual(json.loads(latest.read_text())["state"], "unavailable")
            self.assertNotIn("secret", latest.read_text())
            self.assertEqual(sleeps, [60.0])

    def test_missing_required_values_cannot_be_live(self):
        async def incomplete(*_args, **_kwargs):
            return {"measurements": {"voltage": 13.3}}
        with tempfile.TemporaryDirectory() as d:
            latest = Path(d) / "latest.json"
            asyncio.run(poll("address", "secret", latest, Path(d) / "history",
                             cycles=1, sample_fn=incomplete))
            state = json.loads(latest.read_text())
            self.assertEqual(state["state"], "unavailable")
            self.assertEqual(state["error_type"], "ValueError")

    def test_record_is_not_a_safety_signal(self):
        state = record("unavailable", error="TimeoutError")
        self.assertIs(state["safety_critical"], False)
        self.assertEqual(state["measurements"], {})


if __name__ == "__main__":
    unittest.main()
