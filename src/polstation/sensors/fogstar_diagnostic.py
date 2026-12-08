"""One-off, non-controlling Bluetooth BMS diagnostic for Polstation commissioning.

This is NOT a safety sensor. No acquisition, dashboard or shutdown service uses it.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from getpass import getpass
import sys
import traceback


def select_device(discovered, address):
    """Pick exactly the requested BLE device; never query unrelated nearby BMSs."""
    for device, advertisement in discovered.values():
        if device.address.casefold() == address.casefold():
            return device, advertisement
    return None


async def query_once(address, *, timeout=15.0, secret=None):
    """Use aiobmsble's supported protocol detection; no raw BLE control commands."""
    try:
        from bleak import BleakScanner
        from aiobmsble import BMSConfig
        from aiobmsble.utils import bms_matching
    except ImportError as exc:
        raise RuntimeError(
            f"Cannot import Bluetooth library API: {exc}. "
            "This diagnostic targets aiobmsble 0.33.x; reinstall "
            "the pinned 'fogstar-diagnostic' extra if versions differ."
        ) from exc

    discovered = await BleakScanner.discover(timeout=timeout, return_adv=True)
    result = select_device(discovered, address)
    if result is None:
        raise RuntimeError("Target BLE device not found. Check battery and phone-app connection.")
    device, advertisement = result
    classes = await bms_matching(advertisement, device.address)
    if not classes:
        raise RuntimeError(
            f"Device {device.name or 'unnamed'} detected but its protocol is not "
            "identified by aiobmsble. Do not guess or send raw BMS commands."
        )
    # A single, targeted query. The library handles protocol-specific telemetry
    # requests; its data are NOT validated for automatic power-off decisions.
    # The library uses secret only for an application-level authentication
    # handshake. No battery settings or FET controls are called here.
    async with classes[0](ble_device=device, config=BMSConfig(secret=secret or "")) as bms:
        sample = await bms.async_update()
    if not sample:
        raise RuntimeError("BMS returned no usable telemetry")
    return {
        "schema_version": 1,
        "source": "fogstar_ble_diagnostic_unverified",
        "device_name": device.name,
        "protocol": classes[0].__module__ + "." + classes[0].__name__,
        "sampled_at_utc": datetime.now(timezone.utc).isoformat(),
        "measurements": sample,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Query exactly one BLE BMS for commissioning; never changes BMS settings"
    )
    parser.add_argument("--address", required=True, help="Bluetooth MAC address (not saved to Git)")
    parser.add_argument("--scan-seconds", type=float, default=15.0)
    parser.add_argument("--debug", action="store_true", help="Print traceback for commissioning faults")
    parser.add_argument("--authenticate", action="store_true", help="Prompt for an optional application-level BMS secret (not echoed or logged)")
    args = parser.parse_args(argv)
    if not 1 <= args.scan_seconds <= 60:
        parser.error("--scan-seconds must be between 1 and 60")
    secret = getpass("BMS application-level secret: ") if args.authenticate else None
    if args.authenticate and (not secret or not secret.isascii() or len(secret) > 32):
        parser.error("BMS secret must be 1-32 ASCII characters")
    try:
        result = asyncio.run(query_once(args.address, timeout=args.scan_seconds, secret=secret))
    except Exception as exc:
        detail = str(exc) or repr(exc)
        print(f"Fogstar BLE diagnostic unavailable ({type(exc).__name__}): {detail}", file=sys.stderr)
        if args.debug:
            traceback.print_exc(file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, default=str, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
