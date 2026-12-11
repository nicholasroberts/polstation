# Polstation low-voltage shutdown commissioning

**Status:** Implemented on `polstation_upgrade`, NOT deployed or armed. The camera recorder and acquisition logic remain unchanged. This opt-in external watchdog reads existing persisted BLE samples and requests an ordinary systemd shutdown only after sustained low voltage. It cannot override the independent Victron Smart BatteryProtect or Fogstar BMS.

## Protection layers

* **Software watchdog:** SmartShunt <= **12.1 V** while discharging, confirmed by distinct fresh samples over >=180 seconds. The 60-second BLE collection cadence gives approximately four readings in that time.
* **Victron Smart BatteryProtect:** user-configured hardware low-voltage disconnect **12.0 V**, restart **13.2 V** (verify actual settings in VictronConnect before field deployment). Its own under-voltage timing and hysteresis apply independently.
* **Fogstar BMS:** leave manufacturer internal protection configured as supplied.

Voltage is not a reliable quantitative estimate of LiFePO4 SOC, so a future SOC warning is advisable but cannot substitute for this independent safeguard.

The watchdog reads `state_root/power/victron/smartshunt-latest.json` as the primary sensor and `state_root/power/fogstar/latest.json` as a cross-check. It requires valid fresh samples <150 seconds old, sane voltage/current, discharging SmartShunt current, and at least three distinct samples spanning >=180 seconds. It resets the countdown on recovery, stale/missing SmartShunt, sampling gaps >125 seconds, charging or disagreement >0.25 V with fresh Fogstar. If Fogstar is unavailable, it may still act using SmartShunt alone. No interpolation or reuse of old values.

An enabled monitor writes `state_root/power/low-voltage-monitor-latest.json` every 30 seconds with its `armed` flag and pending state. Once criteria are met it writes `low-voltage-shutdown-event.json` and, **only if started with --execute**, invokes `/usr/bin/systemctl poweroff`. Systemd ordinarily sends SIGTERM to the acquisition and telemetry services and closes remaining file handles before poweroff; verify camera-recording flush behavior and the worst-case shutdown time under load.

## Safe commissioning

On Pi, after pulling and running all tests, check that both BLE services are enabled/running and that the dashboard and collectors use **the same** storage root. The current trial collectors use `/home/admin/polstation-power-test`; the separate deployed camera/dashboard config may use `/var/lib/polstation/state`. Do not change that existing configuration or move captured images casually. Provide a reviewed common `state_root` for the field installation.

Dry-run CLI:

```sh
polstation-low-voltage-monitor --state-root /home/admin/polstation-power-test --once
```

To install an independent **dry-run only** service, inspect/edit the supplied `deploy/systemd/polstation-low-voltage-monitor.service` for the actual installation and data paths, then install it to `/etc/systemd/system/`. The example is **disabled by default** and includes no `--execute`. Review root access and safe file ownership first. Start it manually and inspect `journalctl` and the latest status. Do not enable on boot until tested.

Simulate several sets of low, stale, charging, and disagreeing samples against a **separate temporary test state root**, preferably in a hardware-free test environment, verifying dry-run status. Never overwrite the actual latest files being written by collectors.

## Explicit arming procedure (after signoff)

Only after a supervised low-voltage cutover rehearsal, validate actual BatteryProtect settings, shutdown latency, Pi auto-boot after supply return, and recorder data integrity. At that stage, change the reviewed production systemd unit to include `--execute`; the root-owned service is the only component permitted to invoke poweroff. `--execute` is not present in the repository's provided example. Enable the service at boot only after field validation.

The protection is independent of the web dashboard, Wi-Fi, or external network and has no remote-control interface. The Pi cannot shut itself down if it is already frozen or unpowered; BatteryProtect then provides a separate hardware cutoff.
