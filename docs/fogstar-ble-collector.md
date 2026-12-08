# Fogstar Bluetooth telemetry collector — commissioning

This collector is developed on `polstation_upgrade`. It is **not installed as a systemd unit** and does not affect the deployed release at `/opt/polstation/current`. It does not control the Fogstar BMS, MPPT, BatteryProtect, observation recorder, or system shutdown.

## Sampling and files

One authenticated battery read **every 60 seconds** by default (separate from ten-minute image acquisition), including automatic fresh BLE discovery on the next cycle after a failure. Success writes an atomic, replaceable latest JSON and appends one timestamped record to a UTC daily JSONL file; failure immediately replaces latest with an explicit `unavailable` state and **no stale measurements**. Each record is marked `safety_critical=false`. A `starting` record is also emitted.

Daily files `fogstar-YYYY-MM-DD.jsonl` are append-only and kept separate from camera observations. At 60-second intervals there are about **525,600** polling opportunities per 365-day year. No data compression, retention, automatic rotation beyond daily files, or dashboard integration has yet been approved; measure the resulting disk use before unattended deployment.

The initial implementation reconnects for every poll. This favors simple recovery, but needs a real multi-day reliability test before a 12-month deployment.

## Verify and test on the Pi's existing separate diagnostic checkout

Keep the phone app disconnected. In the existing checkout and diagnostic virtual environment:

```sh
cd ~/polstation-upgrade-test
git pull --ff-only origin polstation_upgrade
python -m pip install -e '.[fogstar-diagnostic]'
python -m unittest discover -s tests -v
```

When the tests pass, prepare the BMS application-level secret in a **Pi-local file**, never in the Git repository, CLI arguments, shell history, or chat. The default application-level secret was verified independently during commissioning. The following command prompts without displaying it:

```sh
umask 077
mkdir -p ~/.config/polstation
read -r -s -p 'Fogstar JBD secret: ' FOGSTAR_SECRET; echo
printf '%s\\n' "$FOGSTAR_SECRET" > ~/.config/polstation/fogstar-jbd-secret
unset FOGSTAR_SECRET
chmod 600 ~/.config/polstation/fogstar-jbd-secret
```

On the Pi diagnostic checkout, a bounded **five-sample commissioning run** is:

```sh
bluetoothctl disconnect A4:C1:37:59:D1:3D
polstation-fogstar-collector \\
  --address A4:C1:37:59:D1:3D \\
  --secret-file ~/.config/polstation/fogstar-jbd-secret \\
  --latest ~/polstation-ble-test-data/latest.json \\
  --history-dir ~/polstation-ble-test-data/history \\
  --interval 60 --cycles 5
```

Inspect without printing the secret:

```sh
cat ~/polstation-ble-test-data/latest.json
wc -l ~/polstation-ble-test-data/history/fogstar-*.jsonl
```

The collector currently emits no progress to stdout; inspect the files after the bounded run. If any read fails, the corresponding record has `state=unavailable`, `error_type`, no last-success value, and no misleading zero. If Bluetooth is unavailable during the entire run, all reads fail safely without changing any BMS settings.

**Before deployment:** verify the collector tests and five samples on the Pi; compare to Fogstar app; then check repeated cycles, reconnect when the phone has held the link, Pi reboot and outage behavior, log volume/retention, and a systemd unit using protected credentials. Historical telemetry and the instrument dashboard remain unchanged until a separate reviewed integration commit.
