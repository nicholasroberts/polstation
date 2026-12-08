# Fogstar BLE diagnostic — commissioning only

This is an **opt-in, one-off test**, not an acquisition or dashboard service. It does not write system records, edit battery settings, or command battery charge/discharge switches. A protocol-specific library may send telemetry request frames to read data. **Do not use this Bluetooth data for safety-critical battery protection or automatic Pi shutdown.**

## What we know (8 December 2026)

The Pi 5 Bluetooth controller is working. The likely Fogstar Drift Gen2 12V 334Ah battery advertises `DA04SK01-300A`; the observed address was `A4:C1:37:59:D1:3D`. BlueZ connected successfully and discovered `FF01` read/notify and `FF02` vendor characteristics. A direct read of `FF01` returned zeros, not telemetry. BMS protocol compatibility remains **unverified**. Separately, `BatteryProtect HQ2552U6DPN` was found on BLE.

## GitHub workflow

All changes originate on `polstation_upgrade`. Keep `/opt/polstation/current` and deployed systemd units unchanged until a reviewed, versioned release is prepared. This command is **not** part of `polstation-sensor-preview` and does not enable a recorder.

The diagnostic is pinned to **aiobmsble 0.33.x** because its discovery API is `bms_matching` (newer prerelease versions use `identify`). The upstream [aiobmsble](https://github.com/patman15/aiobmsble) library requires Python **3.12+**; the existing Polstation application can run on 3.11. Check the Pi interpreter first with `python3 --version`. If 3.12 is absent, stop here and plan a compatible versioned diagnostic release rather than changing the running virtual environment.

On a checked-out, versioned test release of this branch in a separate virtual environment:

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[fogstar-diagnostic]'
python -m unittest discover -s tests -v
polstation-fogstar-diagnostic --address A4:C1:37:59:D1:3D
```

Only execute this on a **diagnostic checkout**; do not replace `/opt/polstation/current` or run against an unreviewed production release. Disconnect the phone's Fogstar app and any active `bluetoothctl` session from the BMS before running.

The diagnostic scans for *only* the requested address, asks the library to identify the BMS protocol, performs one query, and prints timestamped JSON with the upstream measurement keys. Exit code 1 and an error message mean no valid telemetry was obtained; **do not substitute zeros**. The library might not support this BMS, and its readings are unvalidated.

## Before integrating into system records

1. Match the device against the battery's Fogstar app identity and verify SoC, voltage, current, temperature and per-cell voltages against the app.
2. Check units, current sign, sample cadence, signal loss, authentication and restart after reboot.
3. Record which values come from Fogstar BMS versus Victron SmartShunt. The latter is the intended primary SoC monitor, subject to its own calibration and independent validation.
4. Keep secrets, paired-device tokens and local device configuration out of Git. Review diagnostic logs before sharing (BLE addresses may need redaction).

References: [aiobmsble quick start](https://patman15.github.io/aiobmsble/aiobmsble.html), [Fogstar Drift Gen2 product](https://www.fogstar.co.uk/products/fogstar-drift-12v-334ah-lithium-leisure-battery-gen2).

## 8 December compatibility fix

The initial Pi run raised a misleading "dependencies missing" error even though `aiobmsble 0.33.0` and `bleak 3.1.0` were installed. The actual traceback showed `identify` is unavailable from `aiobmsble.utils` in version 0.33.0. The diagnostic now imports the version-appropriate `bms_matching`, pins the 0.33 family, and reports underlying import errors instead of hiding them. A regression test checks this import when the optional extra is installed.

On the isolated Pi diagnostic checkout, after pulling the branch:

```sh
git pull --ff-only origin polstation_upgrade
python -m pip install -e '.[fogstar-diagnostic]'
python -m unittest discover -s tests -v
python -c 'from aiobmsble.utils import bms_matching; print("BMS matching API OK")'
polstation-fogstar-diagnostic --address A4:C1:37:59:D1:3D
```

Do not copy this change into the deployed release or enable any power-dependent action until real readings are validated.

## 8 December: JBD read timeout and optional authentication

On the Pi, the BMS was found and identified as `aiobmsble.bms.jbd_bms.BMS`, but `async_update()` timed out at the first JBD read request (`0x03`). That is **not** proof of a BLE transport failure: the device connected and reached the command wait. A different Fogstar Drift model was reported to require a JBD application-level authentication exchange before handling ordinary read commands ([BMS_BLE-HA #622](https://github.com/patman15/BMS_BLE-HA/issues/622)). This *may or may not* apply to the user's `DA04SK01-300A` battery.

The version-pinned upstream JBD driver already implements this optional handshake using `BMSConfig(secret=...)`. Polstation's test utility now exposes `--authenticate` which **prompts without echo**; the secret is neither saved in a file nor included in command-line arguments, Git history, or JSON output. Do not put a secret in a command line or send it in a chat transcript. No battery settings or MOSFET control functions are used; the handshake is not a battery configuration change.

At the isolated upgrade checkout after pulling and running tests:

```sh
bluetoothctl disconnect A4:C1:37:59:D1:3D
polstation-fogstar-diagnostic --address A4:C1:37:59:D1:3D --scan-seconds 30 --authenticate --debug
```

For a specific *other* Fogstar model, a six-zero factory default was reported by users in the linked issue. Do not assume that is the user's battery secret or brute-force it. If appropriate, verify the default with Fogstar documentation/app or support first. Compare any resulting battery values with the official app, particularly current and capacity scaling, which have been contested for certain Fogstar firmware variants.
