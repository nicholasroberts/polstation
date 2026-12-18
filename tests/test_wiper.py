"""Simulate GPIO17 wiper operations without energizing real hardware."""
import threading
import unittest
from unittest.mock import Mock

from polstation.acquisition.wiper import WiperController, WiperError


SETTINGS = {"enabled": True, "gpio_bcm": 17, "wipes": 2,
            "pulse_seconds": 0.5, "park_wait_seconds": 5.0}


class FakeRelay:
    def __init__(self, pin, *, active_high, initial_value):
        self.arguments = (pin, active_high, initial_value)
        self.events = []
        self.state = initial_value

    def on(self):
        self.events.append("on")
        self.state = True

    def off(self):
        self.events.append("off")
        self.state = False

    def close(self):
        self.events.append("close")


class FakeStop:
    def __init__(self, interrupted_at=None):
        self.calls = []
        self.interrupted_at = interrupted_at

    def is_set(self):
        return False

    def wait(self, seconds):
        self.calls.append(seconds)
        return len(self.calls) == self.interrupted_at


class WiperTests(unittest.TestCase):
    def test_two_pulses_wait_for_self_park_and_start_low(self):
        relay = FakeRelay(17, active_high=True, initial_value=False)
        stop = FakeStop()
        with WiperController(SETTINGS, output_factory=lambda *a, **kw: relay) as controller:
            self.assertEqual(relay.arguments, (17, True, False))
            self.assertFalse(relay.state)
            self.assertTrue(controller.wipe_before_observation(stop))
            self.assertFalse(relay.state)
        self.assertEqual(stop.calls, [0.5, 5.0, 0.5, 5.0])
        self.assertEqual(relay.events.count("on"), 2)
        self.assertEqual(relay.events[-1], "close")
        self.assertFalse(relay.state)

    def test_shutdown_during_pulse_releases_immediately(self):
        relay = FakeRelay(17, active_high=True, initial_value=False)
        with WiperController(SETTINGS, output_factory=lambda *a, **kw: relay) as controller:
            self.assertFalse(controller.wipe_before_observation(FakeStop(interrupted_at=1)))
            self.assertFalse(relay.state)
        self.assertEqual(relay.events.count("on"), 1)

    def test_failed_relay_operation_cannot_begin_capture(self):
        relay = FakeRelay(17, active_high=True, initial_value=False)
        def broken():
            raise OSError("GPIO unavailable")
        relay.on = broken
        with WiperController(SETTINGS, output_factory=lambda *a, **kw: relay) as controller:
            with self.assertRaises(WiperError):
                controller.wipe_before_observation(FakeStop())
            self.assertFalse(relay.state)

    def test_context_releases_gpio_after_exception(self):
        relay = FakeRelay(17, active_high=True, initial_value=False)
        with self.assertRaises(RuntimeError):
            with WiperController(SETTINGS, output_factory=lambda *a, **kw: relay):
                raise RuntimeError("camera failure")
        self.assertFalse(relay.state)
        self.assertEqual(relay.events[-1], "close")


if __name__ == "__main__":
    unittest.main()
