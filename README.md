# polstation

Python scaffold for a Raspberry Pi 5 sky-polarization instrument intended for a
year-long unattended deployment. **This is not field-ready software.** A timed
recorder now writes immutable three-camera Mono12 observation bundles on
UTC-aligned slots, but its exposure policy, synchronization, power-loss behavior,
storage endurance and long-duration recovery still require field validation. A
separate Pi-tested Vimba X diagnostic captures bounded Mono8 previews
and can calculate diagnostic DoLP/AoP previews, optionally using an explicitly
identified provisional relative-sensitivity normalization. A separate read-only sensor diagnostic publishes BME280 measurements; power telemetry is supplied by independent Fogstar and Victron collectors. Diagnostic previews are never
scientific observations.

Planned hardware: three Allied Vision Mako G-223B PoE cameras, a BME280 over I2C,
and a Victron SmartSolar 150/100, SmartShunt and Smart BatteryProtect via read-only BLE Instant Readout, plus Fogstar BMS via authenticated BLE. Camera serials, polarizer
angles, triggering, calibration, and bus parameters require commissioning.

For the commissioned lab system, start here:

- [Power on and open the dashboard](docs/quickstart.md)

## Local development

Python 3.11 or later:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
polstation-check-config --config config/default.yaml
polstation-acquisition --config config/default.yaml --once
polstation-acquisition --config config/default.yaml
```

In a second activated terminal:

```sh
polstation-dashboard --config config/default.yaml
```

Visit http://127.0.0.1:8000. Status explicitly reports `hardware_ready: false`.
The dashboard reads a shared status file; it does not control acquisition.
Missing, stale, stopped, or low-disk status produces HTTP 503 at `/api/status`.
HTTP 200 indicates scaffold liveness only.

Configuration files are complete standalone YAML documents, not overlays.
Relative storage paths resolve against the configuration file directory.
`config/default.yaml` is for local development; `config/example_field_config.yaml`
is a deployment template. There are no camera SDK, I2C, or Modbus dependencies.

## Try the three-camera demo on your Mac

No Pi, cameras, acquisition service, or additional dependencies are needed. From
this repository, after the local installation above:

```sh
. .venv/bin/activate
polstation-dashboard --config config/default.yaml --demo
```

Open **http://127.0.0.1:8000** in Safari or Chrome. Stop the server with `Ctrl+C`.
If port 8000 is already occupied by the scaffold dashboard, stop that process
first, or copy the configuration to an ignored `config/local-demo.yaml` and
change `dashboard.port` in that copy before launching with its path.

The demo shows three synthetic sky previews with simulated exposure, gain,
frame numbers, UTC timestamps and frame age. The prominent **DEMO — no cameras
connected** banner stays visible. These are illustrative graphics, not actual
Mako images, calibrated sky models or synchronized observations.

Use **Demo scenario** to switch between:

- **All cameras live:** all three simulated frames advance approximately once
  per second while the page is open.
- **Stale + disconnected:** camera 1 advances, camera 2 retains a deliberately
  old frozen frame with its growing age, and camera 3 has no preview.

Switching back restores all three simulated feeds. If the server stops or
requests fail, the page marks the previews unavailable and retains any last
image for context. It retries automatically. The displayed clock is laptop local
time; frame timestamps are UTC. Exposure and gain are labelled simulated even
when a camera is disconnected; they are not device readbacks.

Demo mode writes no images, scientific metadata, calibration data or health
files. It does not change the acquisition service or enable any hardware driver.
Without `--demo`, the original scaffold status page remains in use. The systemd
templates do not enable demo mode.

The read-only `/api/previews?scenario=live` endpoint returns in-memory snapshots
from a separate `DemoPreviewSource`; `scenario=faults` selects the fault example.
The simulator computes frames on request, with no capture worker or growing frame
queue. The dashboard only renders these snapshots.

## Diagnostic preview with three real cameras

An initial hardware-preview path has been verified on the Pi 5. It is a bounded
diagnostic, not scientific acquisition: the producer issues barrier-released
software-parallel Mono8 capture requests to the three cameras, publishes
replaceable latest-frame previews, and records no observations. Request timing
is reported, but exposure synchronization has not been measured; frames remain
unregistered and the preview is not a complete scientific calibration.

`camera_preview.stream_bytes_per_second` optionally sets the Vimba X
`StreamBytesPerSecond` limit on each camera for the duration of the preview and
restores the preceding values on clean shutdown. Leave it `null` until the
deployed camera network has been measured. The commissioned Pi 5/TSW101 path
completed 90 of 90 software-parallel Mono8 frames with a configured
30,000,000 bytes/s per camera; that site value belongs in the ignored field
configuration, not the repository default.

For the polarization diagnostic, use an ignored local configuration that maps
the three camera IDs to the physically verified analyser angles 0°, 45°, and
90°. Hardware IDs are intentionally not stored in this repository. When all
three mapped frames are available, the dashboard shows a DoLP map on a fixed
plasma 0–100% scale and a sensor-relative AoP map on a fixed cyclic cmocean phase
0–180° scale. The page labels both products as software-parallel but
unregistered and synchronization-unverified, and either radiometrically
uncalibrated or provisionally relative-sensitivity-normalized. The latter
requires all three positive
`preview_relative_gain` values and a `provenance.calibration_id`; dark and flat
corrections remain absent and are stated on the page.

With the SDK-matched VmbPy environment active and all three cameras discovered:

```sh
polstation-camera-preview --config config/local-preview.yaml --interval 1
```

Run the read-only dashboard separately:

```sh
polstation-dashboard --config config/local-preview.yaml --hardware-preview
```

The dashboard continues to bind to Pi loopback. From the laptop, forward a local
port and browse to `http://127.0.0.1:8080`:

```sh
ssh -N -L 8080:127.0.0.1:8000 OPERATOR@ACTUAL_PI_ADDRESS
```

The producer temporarily selects a 1500-byte camera packet, Mono8, free-run
triggering, and bounded shared auto-exposure, and restores the preceding values
on clean shutdown. The same exposure is applied to all three cameras; independent
camera auto-exposure is disabled so it cannot corrupt the analyser ratios. Stop it with
`Ctrl+C`. Do not use this path as evidence of synchronized exposure or raw-data
preservation.

## Environment and power telemetry

The BME280 remains an independent read-only I2C environmental sensor. The older
EPEVER Modbus reader, configuration, dependencies and displayed controller
cards have been removed from the active application. Historical commissioning
notes remain in `docs/commissioning/` for provenance.

The power integration uses an independent authenticated Fogstar BLE collector and
one passive Victron collector for the SmartShunt, SmartSolar and BatteryProtect,
all at 60-second intervals. The dashboard reads append-only historical JSONL
and the most recent freshness-checked snapshots without opening hardware
connections. The rolling 24-hour graphs show SmartShunt SOC and signed battery
power, with gaps for failed readings. BatteryProtect output state, voltages and
warnings are visible; PV voltage/current are not invented from BLE.

The low-voltage shutdown watchdog is an independent, opt-in service that
requires sustained SmartShunt discharge at <=12.1 V over at least 180 seconds.
It refuses to act on missing or stale readings, reports state to the dashboard
and is **dry-run by default**. The supplied systemd unit is **not enabled**.
Commission and test it before adding `--execute` in a production unit; only
then may the dedicated root-owned watchdog call `systemctl poweroff`.
The camera recorder code has not been modified.

See [power telemetry dashboard and commissioning](docs/power-telemetry-dashboard.md)
and [low voltage watchdog](docs/low-voltage-shutdown.md).

## Timed raw observations

`polstation-observation-recorder` schedules one three-camera observation every
10 minutes by default and preserves original Mono12 buffers, hashes, effective
configuration, camera settings, timestamps, sensor snapshot and provenance. It
uses bounded software-parallel requests and explicitly records synchronization
as unverified. Failed attempts remain on disk without a completion manifest, and
the recorder never performs automatic raw-data deletion. Its replaceable status
snapshot supplies the dashboard’s recorder state and “time since acquisition.”

The recorder requires exclusive camera ownership and conflicts with the
diagnostic camera-preview service. Its systemd unit is installed but not enabled
by the standard preview deployment. Configure the measured safe GigE stream
limit and follow [operations](docs/operations.md) before hardware testing.

## Repository and deployment

Code lives under `src/polstation/`; `tests/` is hardware-independent.
`deploy/systemd/` contains separate camera-preview, sensor-preview and dashboard
units plus a target that manages the diagnostic stack as one operator action,
and a separate timed-recorder unit requiring explicit commissioning.
The units keep hardware access out of the web process, restart failed processes,
and preserve the dashboard's loopback-only binding.

- [Architecture](docs/architecture.md)
- [Lab dashboard quickstart](docs/quickstart.md)
- [Data and provenance](docs/data-format.md)
- [Calibration](docs/calibration.md)
- [First SSH and Vimba X camera bring-up](docs/first-boot.md)
- [2026-09-28 Pi/Vimba X commissioning record](docs/commissioning/2026-09-28-pi5-vimbax-camera-bring-up.md)
- [2026-09-30 BME280 and EPEVER communications record](docs/commissioning/2026-09-30-environment-and-mppt-comms.md)
- [2026-09-30 persistent preview-services record](docs/commissioning/2026-09-30-systemd-preview-services.md)
- [Local → GitHub → Pi workflow](docs/deployment.md)
- [Operations and recovery](docs/operations.md)

Keep raw images, normal experimental data, logs, local configuration and large
calibration arrays outside Git. Small reviewed calibration metadata and procedures
may be tracked. Repository visibility is managed on GitHub; this scaffold does
not verify or change its visibility.


## Power telemetry upgrade (development)

The `polstation_upgrade` branch adds Fogstar and four-source read-only power collection, a power API, and rolling 24-hour SOC and signed-power graphs, plus a separately disabled low-voltage monitor. These are not deployed or activated by merging code alone. See [power telemetry and dashboard commissioning](docs/power-telemetry-dashboard.md) for the protected-key setup, pilot commands, tests and unresolved field checks.
