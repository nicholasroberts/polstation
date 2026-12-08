# Labbook: Polstation power-system and software upgrade

Date: 2026-12-08  
Status: In progress — recorder stopped on Pi; BLE connectivity established; telemetry decoding unverified

## Context and scope

The original commissioned Polstation used a Raspberry Pi 5, three cameras, a BME280, and an EPEVER Tracer 2210AN over USB/RS485. The power system is being replaced by two LONGi PV panels in series, a Victron SmartSolar MPPT 150/100, a Fogstar Drift Gen2 12 V 334 Ah LiFePO4 battery, a Victron SmartShunt IP65 500 A, and a Victron Smart BatteryProtect 65 A. The former EPEVER USB/RS485 monitoring path may no longer be connected. Preserve camera acquisition, raw observations, existing logs and provenance; do not represent the new hardware as commissioned until tested.

The five work packages below are sequential. Keep acquisition **off** until the new monitoring and protection paths have been tested. Preserve the dashboard and SSH access while stopping the recorder.

## 1. Stop active acquisition — first task

- [x] Inspect service state and confirm what is actually acquiring data (recorder PID 968 before stopping).
- [x] Stop the timed observation recorder and disable automatic activation; verified `inactive` / `disabled` / no process on Pi.
- [ ] Check for timers, cron jobs or other services that could restart acquisition.
- [ ] Confirm recording is stopped, note the last complete observation, and inspect logs for clean shutdown.
- [ ] Leave SSH and dashboard available. Existing camera-preview services are a separate decision.

Repository-documented recorder service: `polstation-observation-recorder.service`. On the Pi:

```sh
sudo systemctl status polstation-observation-recorder.service --no-pager
sudo systemctl stop polstation-observation-recorder.service
sudo systemctl disable polstation-observation-recorder.service
systemctl is-active polstation-observation-recorder.service
systemctl is-enabled polstation-observation-recorder.service
sudo systemctl list-timers --all | grep -Ei 'polstation|capture|observation'
sudo journalctl -u polstation-observation-recorder.service -n 60 --no-pager
```

Expected results after stopping: `inactive` and `disabled`. If the service is not found, inspect `systemctl list-units --type=service --all | grep -Ei 'polstation|capture|acquisition'` and `pgrep -af 'polstation|capture|acquisition'` before making changes. Existing commissioning operations: [docs/operations.md](../operations.md).

## 2. Test Bluetooth to Fogstar battery

- [x] Check Raspberry Pi 5 Bluetooth controller using `bluetoothctl list` and `bluetoothctl show` (powered on, central role supported).
- [x] Scan and identify battery candidate `DA04SK01-300A` and `BatteryProtect HQ2552U6DPN` (confirm identity against Fogstar app).
- [ ] Determine whether its BLE protocol can be read reliably on Linux, with supported authentication if required.
- [ ] Compare readings against the Fogstar app: SoC, terminal voltage, charge/discharge current, cell voltages, temperature and BMS faults.
- [ ] Record identifiers, permissions, reading cadence, failure/recovery behavior, and whether access survives reboot. Do not log credentials or sensitive keys.

## 3. Integrate Victron device readings

- [ ] Inventory physical interfaces and USB/serial identifiers: `lsusb`, `ls -l /dev/serial/by-id/`; establish exact SmartSolar model, interfaces and current wiring.
- [ ] Prefer independently verified VE.Direct-to-USB data sources for SmartShunt and MPPT where possible; Bluetooth only if protocol and data reliability are verified.
- [ ] SmartShunt: SoC, voltage, battery current, consumed Ah, remaining-time estimate and sync/health status.
- [ ] MPPT: PV voltage/power, charging current and state, energy yield and faults.
- [ ] Smart BatteryProtect: determine what status/errors/alarms can actually be read remotely (do not assume full telemetry); document any data unavailable without a supported integration.
- [ ] Identify which device is authoritative for each value and define missing/stale/disconnected states.
- [ ] Retire only the obsolete EPEVER live collector after confirming that the new data path works; keep its historical records.

## 4. Dashboard and persistent system records

- [ ] Preserve existing dashboard layout, raw image records, provenance, and environment (BME280) data.
- [ ] Add battery SoC, voltage/current, solar production, charging state, BatteryProtect status if observable, battery temperature and faults.
- [ ] Show source device, sample UTC timestamp, age and stale/unavailable status on each measurement. Never interpret missing data as zero.
- [ ] Persist time-series telemetry at an agreed bounded cadence (initial proposal: 60 s) and log discrete events including warnings, disconnections, recovery and shutdown decisions.
- [ ] Preserve historical EPEVER measurements with explicit source metadata; add schema migrations/tests as needed.
- [ ] Verify dashboard updates and logging with test fixtures, then on the Pi using real data.

## 5. Graceful shutdown and autonomous recovery

- [ ] Configure the Fogstar 334 Ah battery capacity and verify SmartShunt SoC synchronisation before trusting thresholds.
- [ ] Implement conservative, configurable policy: **provisional only** warning/acquisition pause below 25% SoC; graceful shutdown below 15% SoC continuously for 5 minutes; independently verified emergency voltage trigger; telemetry-loss fault handling.
- [ ] Before shutdown: stop observations cleanly, flush telemetry and files, record reason/timestamp, then ask systemd to power off. Test initially in dry-run mode without actually shutting down.
- [ ] Configure Smart BatteryProtect voltage-based disconnect and reconnect settings in VictronConnect following the official manual and Fogstar limits. It is a voltage-controlled switch, **not** directly controlled by SmartShunt SoC in this layout.
- [ ] Confirm there is enough voltage/energy margin for Linux to shut down **before** BatteryProtect removes power.
- [ ] Test actual recovery from low-power shutdown. A Pi shut down while power remains applied does **not** necessarily reboot on voltage recovery: verify a real supply interruption/reapplication or specify a hardware wake solution. Do not assume automatic restart.
- [ ] Test cycling and failure cases on the lab bench before enabling unattended operation. Do not change BMS safety limits or bypass the BMS.

## Acceptance checks

- [ ] Recorder stopped and remains disabled following reboot until explicitly re-enabled.
- [ ] Bluetooth and sensor links verified against manufacturer apps/readbacks.
- [ ] Monitoring services tolerate absent and stale devices and do not overwrite historical records.
- [ ] Dashboard and telemetry logs match real measurements with timestamps.
- [ ] Dry-run shutdown generates correct audit events; deliberate bench shutdown completes cleanly.
- [ ] BatteryProtect disconnect/reconnect and Pi restart behavior demonstrated in an integrated test.
- [ ] Installation procedures and revised configuration committed; deployment remains marked **not yet field-ready** until verified.

## Open questions

1. Exact SmartSolar 150/100 model and installed communication interface.
2. Fogstar BLE access method and authentication.
3. Smart BatteryProtect telemetry availability without a GX device.
4. Measured voltage, SoC and startup-current thresholds under real winter loads.
5. Hardware needed (if any) to re-power the Pi after its orderly shutdown.

## Progress record: 2026-12-08 — BLE commissioning

- Recorder verified inactive and disabled; dashboard, sensor-preview and system-summary were running when inspected.
- Pi 5 built-in Bluetooth: enabled and operational.
- Battery candidate `DA04SK01-300A` at `A4:C1:37:59:D1:3D`: BLE connection succeeded and GATT services resolved. Vendor UUIDs `FF00` (`FF01` read/notify, `FF02`) and `FA00` were observed. Reading `FF01` returned 20 zero bytes, **not** battery SoC or voltage. No BMS configuration commands were sent.
- Victron BatteryProtect identified as `BatteryProtect HQ2552U6DPN`. Other Victron advertisements exist but remain unmapped.
- Added an optional, standalone `polstation-fogstar-diagnostic` command to the upgrade branch, using `aiobmsble` to attempt a targeted telemetry query. **Untested on Pi**, and not integrated into the dashboard, persistent logger, or shutdown controller.
- Upstream `aiobmsble` requires Python 3.12+; core Polstation allows 3.11+. Check Pi Python and avoid touching the active deployed release.
- The upstream library expressly warns not to rely on its readings for safety-critical protection. BatteryProtect and independent battery protection remain primary.
- Commissioning instructions: [Fogstar BLE diagnostic](../fogstar-ble-diagnostic.md).
