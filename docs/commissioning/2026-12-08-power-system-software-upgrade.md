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
- [x] Demonstrated first authenticated Linux BLE telemetry read with aiobmsble 0.33.0 JBD driver; repeated polling, reconnect and reboot reliability remain to be tested.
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

## Progress record: 2026-12-08 09:34 UTC — first authenticated Fogstar telemetry

**Verified on Raspberry Pi 5 diagnostic checkout of `polstation_upgrade`, not the deployed systemd release.** Device `DA04SK01-300A` at `A4:C1:37:59:D1:3D` identified as `aiobmsble.bms.jbd_bms.BMS`; Python 3.13.5, aiobmsble 0.33.0, bleak 3.1.0. Bluetooth scan and connection, then authenticated information (`0x03`) and cell-voltage (`0x04`) reads succeeded.

The printed battery PIN was **rejected** by the JBD application-level handshake; the tested six-zero application secret **was accepted**. This is distinct from the battery's printed PIN. No credentials have been committed to the repository, and no BMS settings were changed.

First actual response at `2026-12-08T09:34:56.398613+00:00`:

| Measurement | Value |
| --- | ---: |
| Pack voltage | 13.30 V |
| Current | −0.84 A (discharging) |
| Power | −11.172 W |
| BMS SoC | 92% |
| Reported charge | 308.25 Ah |
| Design capacity | 334 Ah |
| Cycles | 1 |
| Temperature | 16.9 °C (three cell sensors, same reading) |
| Cell voltages | 3.329, 3.330, 3.328, 3.321 V |
| Max–min cell voltage | 0.009 V |
| Balancer | 0 (inactive) |
| BMS problem code | 0 |
| Charge and discharge MOSFETs | both enabled |
| Reported battery charging | false |

The four cells sum to 13.308 V, consistent with the rounded 13.30 V pack reading. The 11.17 W measured draw is close to the anticipated ~11 W baseline, but do not assume the full instrument load or battery protection behavior is verified on this basis. Derived library fields (e.g. `cycle_capacity` and `runtime`) require independent unit/meaning verification; do not map to dashboard until checked. BMS SoC is not necessarily identical to SmartShunt SoC.

### Next validation tasks

- [x] Compare voltage, current sign, SoC, per-cell voltage and temperature directly with Fogstar app — user confirms all displayed values agree (2026-12-08; observational comparison, no captured screenshot).
- [ ] Test repeated reads, disconnect/reconnect, running with phone app closed, Pi reboot, error recovery and stale-data handling.
- [ ] Decide safe secret storage outside Git for eventual unattended service; keep access permissions narrow and do not log secret.
- [ ] Add provenance and persistence, with BMS as a distinct source; **do not** enable SoC-based shutdown using this one sample.

## Validation note: 2026-12-08 — manufacturer-app comparison

User connected via the official Fogstar mobile app after the Pi diagnostic read and confirmed that **all compared measurements matched** the Pi's BLE telemetry: SoC, pack voltage/current, temperature, and individual cell voltages. This validates first-pass decoding and units against the manufacturer's app for this battery, but does **not** establish continuous BLE stability, SoC calibration against SmartShunt, long-term drift, or power-control readiness.

Next: implement separately versioned diagnostic repeat sampling with UTC timestamps, explicit error/stale handling and reconnect tests, still without changing the deployed acquisition/dashboard services or enabling automated shutdown.

## Sampling policy and implementation: 2026-12-08

For the intended **12-month autonomous deployment** and **10-minute image cadence**, the user selected **one Fogstar BMS poll per 60 seconds**, rather than 30 seconds. This is the default in the new, opt-in `polstation-fogstar-collector` utility, developed entirely on the `polstation_upgrade` GitHub branch.

- Each successful sample produces timestamped `latest.json` and an append-only UTC daily `fogstar-YYYY-MM-DD.jsonl` line in a separate telemetry directory, preserving raw images and historical observations.
- Each failed read produces `state=unavailable` with **no carried-forward measurements**, and the following scheduled poll attempts a fresh scan, reconnection and authentication.
- Readout is non-controlling: no BMS setting changes, no shutdown actions; the output is explicitly marked `safety_critical=false`.
- The Bluetooth authentication secret comes from a permission-restricted (0600) file *outside* Git. No secret is passed on the command line or written to the JSON logs.
- The initial implementation deliberately reconnects at each poll; assess reliability and Bluetooth duty-cycle after hardware testing. This may be refined to persistent connections, only after testing.
- **Not yet field commissioned**: collector unit tests must pass on Pi; a bounded live pilot is required before adding a systemd unit, dashboard wiring or protection logic. Evaluate disk growth, retention/rotation, clock validity and recovery from reboot during long-run testing.
