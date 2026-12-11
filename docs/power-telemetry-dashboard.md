# Polstation power telemetry and 24-hour dashboard — trial integration

Status: **development implementation on `polstation_upgrade`, not deployed and not yet tested on the Pi**. Read-only. No shutdown, BMS programming, BatteryProtect changes or alteration of scientific image acquisition. BatteryProtect Instant Readout is now supported optionally by the existing Victron collector; live Pi integration is still pending.

## Sources and authority

- **Fogstar Drift Gen2 334 Ah**: authenticated JBD BLE with `polstation-fogstar-collector`, once per 60 s. Preserve complete reported measurements (voltage, current, SOC, cells, three temperatures, problems, charge/discharge flags) and failures. Existing collector reconnects on each poll.
- **Victron SmartShunt IP65 500 A**: passive encrypted Instant Readout from `victron_ble` 0.9.4. Primary net battery voltage, current, SOC and time remaining. At commissioning: 13.30 V, −0.95 A, 91.9% SOC, −26.9 Ah. The SOC was **manually initialized** from Fogstar 92%, so its agreement does not independently validate calibration.
- **Victron SmartSolar MPPT VE.Can 150/100 rev2**: passive Instant Readout. Solar power, MPPT battery charging current, state, error, yield today and other decoded fields. At commissioning MPPT was OFF, battery 13.25 V, 0 W solar and 0 A charging. The BLE format does not necessarily include PV voltage or PV current: do **not** synthesize these values.
- **Smart BatteryProtect 12/24V-65A**: Instant Readout enabled and successfully decrypted on the Pi (23-byte manufacturer payload). The collector records input/output voltage, output and operating states, alarm, warning, off reason and error via its public getter methods. Read-only; no changes to the device's protective behavior. Its key stays Pi-local.

Net battery power = SmartShunt battery voltage × net SmartShunt current, positive when charging and negative when discharging. It is **not** a direct measurement of the instrument's consumption while MPPT is contributing power. SmartShunt remaining minutes is an estimate based on recent current, not a guaranteed autonomous runtime. `yield_today` should be compared against VictronConnect for units before scientific interpretation.

## Files and data

The current dashboard reads from the configured `storage.state_root`:

```
state_root/power/fogstar/latest.json
state_root/power/fogstar/history/fogstar-YYYY-MM-DD.jsonl
state_root/power/victron/smartshunt-latest.json
state_root/power/victron/smartsolar-latest.json
state_root/power/victron/batteryprotect-latest.json  # if configured
state_root/power/victron/history/{smartshunt,smartsolar,batteryprotect}-YYYY-MM-DD.jsonl
```

History is append-only by UTC day with all decoded measurement fields, timestamps, state, errors and source. The API `/api/power` reports current live values and source age, and `/api/power/history` returns a bounded rolling 24-hour trace, maximum 1,440 points per source. A 150-second age limit prevents a stopped collector from remaining 'live'. In a failed interval the latest record has empty measurements; the graph draws a gap. No telemetry is injected into immutable camera observation bundles or the older EPEVER records.

At one record/minute, a year is ~525,600 records per device. **Storage use, durability and long-term retention must be measured before field deployment**. The collector currently fsyncs each minute and does not prune history; add validated retention or archive policy before the 12-month deployment. The browser reads bounded current status; for the history query it only scans current/previous UTC dates.

## Install and bounded pilot on the separate Pi checkout

Stay in `~/polstation-upgrade-test`. Do not install as a deployed service yet. Keep the phone VictronConnect app disconnected during testing. Continue to keep the observation recorder disabled.

```sh
cd ~/polstation-upgrade-test
git pull --ff-only origin polstation_upgrade
source .venv/bin/activate
python -m pip install -e '.[fogstar-diagnostic,victron-telemetry]'
python -m unittest discover -s tests -v
```

Verify the three Victron key files are private (0600) and that they are not inside Git:

```sh
stat -c '%a %n' ~/.config/polstation/victron-smartshunt.key ~/.config/polstation/victron-smartsolar.key ~/.config/polstation/victron-batteryprotect.key
```

Resolve the actual state root used by the main configured dashboard before running collectors. The following uses `~/polstation-power-test` for a **separate pilot dataset**; the dashboard won't see it until pointed at the same state root or files are deliberately installed under its configured `state_root/power` path.

Terminal A — passive Victron trial (five minutes):

```sh
polstation-victron-collector \
  --smartshunt-address F2:42:72:3B:77:99 \
  --smartsolar-address EA:87:F5:3F:C8:A3 \
  --batteryprotect-address D7:FD:65:D4:6A:43 \
  --smartshunt-key-file ~/.config/polstation/victron-smartshunt.key \
  --smartsolar-key-file ~/.config/polstation/victron-smartsolar.key \
  --batteryprotect-key-file ~/.config/polstation/victron-batteryprotect.key \
  --state-root ~/polstation-power-test \
  --interval 60 --cycles 5
```

Terminal B — simultaneous Fogstar trial, 60 s (five samples):

```sh
polstation-fogstar-collector \
  --address A4:C1:37:59:D1:3D \
  --secret-file ~/.config/polstation/fogstar-jbd-secret \
  --latest ~/polstation-power-test/power/fogstar/latest.json \
  --history-dir ~/polstation-power-test/power/fogstar/history \
  --interval 60 --cycles 5
```

Examine JSON results (never print keys):

```sh
python -m json.tool ~/polstation-power-test/power/victron/smartshunt-latest.json
python -m json.tool ~/polstation-power-test/power/victron/smartsolar-latest.json
python -m json.tool ~/polstation-power-test/power/victron/batteryprotect-latest.json
python -m json.tool ~/polstation-power-test/power/fogstar/latest.json
wc -l ~/polstation-power-test/power/victron/history/*.jsonl
```

Run a test dashboard only after checking the configuration `state_root` and ensuring port 8000 is not occupied. A deployed systemd service should use the *configured* common state root and protected key files with appropriate ownership, startup order and restart policy; do not enable services by copying these pilot commands without review.

## Dashboard behaviour

The dashboard includes six compact battery/solar metrics and two 24 h SVG graphs: SmartShunt SOC and signed battery power. Each is updated every 30 seconds from the read-only API. Time-axis ticks display the past 24 h. Gaps represent missing or failed intervals; sample freshness and source states remain visible. Future extensions may show charging-state bands, PV yield, voltage and 7/30-day views.

## Acceptance still required

- Pi unit tests and API verification (not yet run).
- Concurrent Fogstar active polling and passive Victron scanning (three devices) for at least 24 h, including actual solar charging; compare to manufacturer apps.
- Deliberately interrupt each connection and confirm stale/unavailable flags, gap handling and reconnection.
- Check actual disk growth, Bluetooth duty cycle, timekeeping, Pi reboot and service restart.
- Test the complete dashboard in a browser; verify mobile layout, no hidden broken camera previews, and no fictitious measurements.
- Only then design separate systemd units and production rollout. Automated power control remains **out of scope**.

## BatteryProtect commissioning (December 2026)

The existing `polstation-victron-collector` accepts optional `--batteryprotect-address` and `--batteryprotect-key-file` together. Without these flags, its SmartShunt/SmartSolar operation remains unchanged. The BatteryProtect's real packet starts `10 00`, whereas older devices may start `10 02`; do not restrict the manufacturer-data header to `10 02`. All three use the same passive BLE scanner and 60-second cadence. Missing BatteryProtect packets are recorded as `unavailable`, without substituting last-known values.

The **running** `polstation-victron-trial.service` created during commissioning still has the old two-device ExecStart until its unit configuration is explicitly updated. Pulling the Git branch alone will not enable BatteryProtect recording. Verify a bounded `--cycles 3` test and inspect the new JSON before restarting the persistent service. Never enter encryption keys on the command line or commit them.

Graceful low-voltage shutdown is a separate future deployment feature and is **not** implemented by this collector.
