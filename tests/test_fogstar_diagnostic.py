"""Hardware-free tests for the opt-in Fogstar BLE commissioning diagnostic."""
import io
import importlib.util
from contextlib import redirect_stderr
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from polstation.sensors.fogstar_diagnostic import main, select_device


class FogstarDiagnosticTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("aiobmsble"), "optional aiobmsble is not installed")
    def test_version_033_matching_api_is_available(self):
        # Fail early if the optional dependency changes its public API.
        from aiobmsble.utils import bms_matching
        from aiobmsble.basebms import BaseBMS
        self.assertTrue(callable(bms_matching))
        self.assertTrue(callable(BaseBMS.async_update))
        self.assertFalse(hasattr(BaseBMS, "update"))

    def test_selects_only_requested_address_case_insensitively(self):
        fogstar = SimpleNamespace(address="A4:C1:37:59:D1:3D")
        other = SimpleNamespace(address="D7:FD:65:D4:6A:43")
        devices = {"a": (other, object()), "b": (fogstar, "fogstar-advert")}
        self.assertEqual(select_device(devices, "a4:c1:37:59:d1:3d"), (fogstar, "fogstar-advert"))
        self.assertIsNone(select_device(devices, "00:00:00:00:00:00"))


    def test_authentication_secret_passed_only_from_prompt(self):
        async def diagnostic(_address, *, timeout, secret):
            self.assertEqual(secret, "000000")
            self.assertEqual(timeout, 15.0)
            return {"measurements": {"voltage": 13.2}}
        with patch("polstation.sensors.fogstar_diagnostic.getpass", return_value="000000"):
            with patch("polstation.sensors.fogstar_diagnostic.query_once", diagnostic):
                with patch("sys.stdout", new_callable=io.StringIO) as stdout:
                    self.assertEqual(main(["--address", "A4:C1:37:59:D1:3D", "--authenticate"]), 0)
        self.assertNotIn("000000", stdout.getvalue())

    def test_empty_authentication_secret_rejected(self):
        with patch("polstation.sensors.fogstar_diagnostic.getpass", return_value=""):
            with self.assertRaises(SystemExit) as raised, redirect_stderr(io.StringIO()):
                main(["--address", "A4:C1:37:59:D1:3D", "--authenticate"])
        self.assertEqual(raised.exception.code, 2)

    def test_invalid_scan_interval_rejected_before_accessing_bluetooth(self):
        with self.assertRaises(SystemExit) as raised, redirect_stderr(io.StringIO()):
            main(["--address", "A4:C1:37:59:D1:3D", "--scan-seconds", "0"])
        self.assertEqual(raised.exception.code, 2)


    def test_empty_exception_message_reports_type_and_traceback(self):
        async def failure(*_args, **_kwargs):
            raise TimeoutError()
        stderr = io.StringIO()
        with patch("polstation.sensors.fogstar_diagnostic.query_once", failure):
            with redirect_stderr(stderr):
                code = main(["--address", "A4:C1:37:59:D1:3D", "--debug"])
        self.assertEqual(code, 1)
        self.assertIn("TimeoutError", stderr.getvalue())
        self.assertIn("Traceback", stderr.getvalue())

    def test_query_failure_returns_nonzero(self):
        async def failure(*_args, **_kwargs):
            raise RuntimeError("BMS not found")
        stderr = io.StringIO()
        with patch("polstation.sensors.fogstar_diagnostic.query_once", failure):
            with redirect_stderr(stderr):
                code = main(["--address", "A4:C1:37:59:D1:3D"])
        self.assertEqual(code, 1)
        self.assertIn("BMS not found", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
