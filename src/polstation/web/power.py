"""Bounded read-only power API, independent of acquisition and BLE drivers."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path


SOURCES = {
    "fogstar": "fogstar/latest.json",
    "smartshunt": "victron/smartshunt-latest.json",
    "smartsolar": "victron/smartsolar-latest.json",
    "batteryprotect": "victron/batteryprotect-latest.json",
}


def parse_time(value):
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result if result.tzinfo is not None else None
    except (TypeError, ValueError, AttributeError):
        return None


def read_source(root, name, relative, now, max_age=150):
    path = Path(root) / "power" / relative
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))
        timestamp = parse_time(entry.get("sampled_at_utc"))
        age = (now - timestamp).total_seconds() if timestamp else None
        live = (entry.get("state") == "live" and age is not None
                and -10 <= age <= max_age and isinstance(entry.get("measurements"), dict))
        return {"state": "live" if live else "stale" if entry.get("state") == "live" else "unavailable",
                "sampled_at_utc": entry.get("sampled_at_utc"),
                "age_seconds": round(age, 1) if age is not None else None,
                "error_type": entry.get("error_type"),
                "values": entry["measurements"] if live else {}}
    except (OSError, ValueError, TypeError, KeyError):
        return {"state": "unavailable", "sampled_at_utc": None,
                "age_seconds": None, "error_type": "MissingOrInvalidFile", "values": {}}


def number(value):
    import math
    return value if type(value) in (int, float) and math.isfinite(value) else None


def snapshot(root, now=None):
    now = now or datetime.now(timezone.utc)
    sources = {name: read_source(root, name, filename, now)
               for name, filename in SOURCES.items()}
    shunt = sources["smartshunt"]["values"]
    solar = sources["smartsolar"]["values"]
    bms = sources["fogstar"]["values"]
    protect = sources["batteryprotect"]["values"]
    voltage = number(shunt.get("voltage"))
    current = number(shunt.get("current"))
    runtime = number(shunt.get("remaining_mins"))
    try:
        watchdog = json.loads((Path(root) / "power/low-voltage-monitor-latest.json").read_text())
        age = (now - parse_time(watchdog.get("updated_at_utc"))).total_seconds()
        if not -10 <= age <= 150:
            watchdog = {"state": "stale", "armed": None}
    except (OSError, ValueError, TypeError, AttributeError):
        watchdog = {"state": "unavailable", "armed": None}
    return {
        "schema_version": 1, "updated_at_utc": now.isoformat(),
        "sources": sources,
        "low_voltage_monitor": watchdog,
        "summary": {
            "soc_percent": number(shunt.get("soc")),
            "fogstar_soc_percent": number(bms.get("battery_level")),
            "voltage_v": voltage,
            "current_a": current,
            "net_battery_power_w": round(voltage * current, 2) if voltage is not None and current is not None else None,
            "remaining_mins_estimate": runtime,
            "solar_power_w": number(solar.get("solar_power")),
            "charging_current_a": number(solar.get("battery_charging_current")),
            "charging_state": str(solar["charge_state"]).split(".")[-1] if solar.get("charge_state") is not None else None,
            "yield_today_kwh": number(solar.get("yield_today")),
            "fogstar_temperature_c": number(bms.get("temperature")),
            "fogstar_cell_voltages_v": bms.get("cell_voltages"),
            "fogstar_problem": bms.get("problem"),
            "shunt_alarm": str(shunt["alarm"]).split(".")[-1] if shunt.get("alarm") is not None else None,
            "mppt_error": str(solar["charger_error"]).split(".")[-1] if solar.get("charger_error") is not None else None,
            "batteryprotect_input_voltage_v": number(protect.get("input_voltage")),
            "batteryprotect_output_voltage_v": number(protect.get("output_voltage")),
            "batteryprotect_output_state": protect.get("output_state"),
            "batteryprotect_device_state": protect.get("device_state"),
            "batteryprotect_alarm": protect.get("alarm_reason"),
            "batteryprotect_warning": protect.get("warning_reason"),
            "batteryprotect_off_reason": protect.get("off_reason"),
            "batteryprotect_error": protect.get("error_code"),
        },
    }


def history(root, now=None, hours=24, max_points=1440):
    """Return bounded 24-hour series, reading only the relevant two UTC dates.

    Source records retain all measurements in separate append-only JSONL logs.
    Include null values across stale/unavailable periods; never interpolate.
    """
    now = now or datetime.now(timezone.utc)
    start = now - timedelta(hours=hours)
    output = {}
    paths = {
        "smartshunt": Path(root) / "power/victron/history",
        "smartsolar": Path(root) / "power/victron/history",
        "fogstar": Path(root) / "power/fogstar/history",
        "batteryprotect": Path(root) / "power/victron/history",
    }
    for name, folder in paths.items():
        rows = []
        for day in sorted({start.date(), now.date()}):
            filename = folder / f"{name}-{day.isoformat()}.jsonl"
            try:
                with filename.open(encoding="utf-8") as stream:
                    for line in stream:
                        try:
                            item = json.loads(line)
                            timestamp = parse_time(item.get("updated_at_utc"))
                            if timestamp and start <= timestamp <= now:
                                values = item.get("measurements") if item.get("state") == "live" else {}
                                if not isinstance(values, dict):
                                    values = {}
                                row = {"time": timestamp.isoformat(), "state": item.get("state")}
                                if name == "smartshunt":
                                    row.update({"soc": number(values.get("soc")),
                                                "voltage": number(values.get("voltage")),
                                                "current": number(values.get("current"))})
                                    v, a = row["voltage"], row["current"]
                                    row["power_w"] = round(v * a, 2) if v is not None and a is not None else None
                                elif name == "smartsolar":
                                    row.update({"solar_power_w": number(values.get("solar_power")),
                                                "charging_current_a": number(values.get("battery_charging_current")),
                                                "charge_state": values.get("charge_state")})
                                elif name == "fogstar":
                                    row.update({"soc": number(values.get("battery_level")),
                                                "voltage": number(values.get("voltage")),
                                                "current": number(values.get("current"))})
                                else:
                                    row.update({"input_voltage": number(values.get("input_voltage")),
                                                "output_voltage": number(values.get("output_voltage")),
                                                "output_state": values.get("output_state"),
                                                "device_state": values.get("device_state"),
                                                "alarm_reason": values.get("alarm_reason"),
                                                "warning_reason": values.get("warning_reason")})
                                rows.append(row)
                        except (ValueError, TypeError):
                            continue
            except OSError:
                pass
        output[name] = rows[-max_points:]
    return {"schema_version": 1, "window_hours": hours, "series": output,
            "generated_at_utc": now.isoformat()}
