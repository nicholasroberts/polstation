"""Bounded, read-only BME280 environmental latest-value publisher."""

import argparse
from datetime import datetime, timezone
import logging
from pathlib import Path
import signal
import threading
import time

from polstation.config import load_config
from polstation.logging.setup import configure
from polstation.storage.layout import prepare_state
from polstation.storage.manifests import write_json

logger = logging.getLogger(__name__)


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def sample_bme280(settings):
    """Read one compensated BME280 sample without retaining the bus handle."""
    import bme280
    import smbus2

    bus_number = settings.get("bus")
    address = settings.get("address")
    if type(bus_number) is not int or type(address) is not int:
        raise ValueError("BME280 bus and address are not configured")
    bus = smbus2.SMBus(bus_number)
    try:
        calibration = bme280.load_calibration_params(bus, address)
        sample = bme280.sample(bus, address, calibration)
        return {
            "temperature_c": round(float(sample.temperature), 3),
            "pressure_hpa": round(float(sample.pressure), 3),
            "humidity_percent": round(float(sample.humidity), 3),
        }
    finally:
        bus.close()


def sensor_snapshot(config, samplers=None):
    samplers = samplers if samplers is not None else {"bme280": sample_bme280}
    sensors = {}
    for name, sampler in samplers.items():
        started = time.monotonic()
        try:
            values = sampler(config["sensors"][name])
            sensors[name] = {
                "state": "live",
                "sampled_at_utc": _utc_now(),
                "sample_duration_ms": round((time.monotonic() - started) * 1000, 1),
                "values": values,
            }
        except Exception as error:
            logger.exception("Sensor sample failed for %s", name)
            sensors[name] = {
                "state": "unavailable",
                "sampled_at_utc": None,
                "sample_duration_ms": round((time.monotonic() - started) * 1000, 1),
                "error": str(error),
                "values": {},
            }
    return {
        "schema_version": 1,
        "mode": "hardware-sensors",
        "updated_at_utc": _utc_now(),
        "sensors": sensors,
    }


def run_sensor_preview(config, stop, *, interval=5.0, samplers=None):
    prepare_state(config)
    output = Path(config["storage"]["state_root"]) / "sensor-preview.json"
    while not stop.is_set():
        cycle_started = time.monotonic()
        write_json(output, sensor_snapshot(config, samplers), replace=True)
        stop.wait(max(0.0, interval - (time.monotonic() - cycle_started)))


def main():
    parser = argparse.ArgumentParser(description="Publish bounded read-only sensor telemetry")
    parser.add_argument("--config", required=True)
    parser.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args()
    if args.interval <= 0:
        parser.error("--interval must be positive")
    configure()
    stop = threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    run_sensor_preview(load_config(args.config), stop, interval=args.interval)


if __name__ == "__main__":
    main()
