# Polstation GPIO17 wiper control (supervised commissioning)

The SFWM1-0564-01 motor has a **12 V**, **3 A fused** supply and an
internal self-parking circuit. The motor's S terminal goes to the DFR0473
relay COM; relay NO goes to the **12 V negative bus**, NC is unused.
This is isolated from the Pi control side. On the Pi, DFR0473 + uses
**physical pin 17 (3.3 V)**, - uses **physical pin 9 (GND)**, and D uses
**physical pin 11 (BCM GPIO17)**. The BME280 remains on physical
**pins 1, 3, 5, 6**.

## Startup and safety

* **Off by default:** `wiper.enabled: false`. Existing recorders never
  attempt GPIO access until explicitly commissioned.
* The enabled recorder initializes GPIO17 as an active-high output with
  `initial_value=False` and calls `off()` before opening the cameras.
* Each wipe uses a 0.5 s HIGH pulse and then explicitly sets the GPIO
  LOW. Wait 5 s for the mechanical self-parking movement after **each**
  pulse. Two pulses precede every image acquisition. A SIGTERM stop
  request interrupts the wait and releases the relay.
* Recorder shutdown/uncaught exceptions run the GPIO close handler,
  which sets it LOW. This cannot protect against hardware failure,
  power interruption, the earliest boot phase, or a forced SIGKILL.
* **Physical fail-safe required before unattended deployment:** fit a
  **10 kΩ pull-down resistor** from physical pin 11 (GPIO17 / relay D)
  to physical pin 9 (GND / relay -). This biases the relay input LOW
  whenever the Pi has not yet configured the pin; it is in parallel
  with the relay control input. Verify the relay stays off throughout
  Pi power-up, normal reboot, and shutdown. No 12 V supply is ever
  connected to a Pi pin.
* The parking mechanism has **no position sensor** wired back to the Pi.
  We cannot claim to have measured parking; five supervised sweeps
  succeeded, and the delay is based on that field test.
* If the wiper GPIO fails, the observation is marked `failed-wiper`
  and that capture is skipped. The existing immutable scientific data
  is left untouched.

## Configuration (after supervised startup testing)

Add or set this block in **a copied or carefully edited production
configuration**, not the locked recorder's current running release:

```yaml
wiper:
  enabled: true
  gpio_bcm: 17
  wipes: 2
  pulse_seconds: 0.5
  park_wait_seconds: 5.0
```

The default setting is disabled; do not enable during routine production
until the GPIO environment, systemd permissions and boot-state test have
passed. A new release must install the optional `.[wiper]` extra.
Use the **same service account as the recorder** when testing GPIO
access; `admin` success does not establish `polstation` access.
Only one process may control GPIO17. Retire any separate wiper test
scripts/services before enabling.

In scheduled mode, two wipes begin **11 seconds before** the UTC
observation slot (2 × [0.5 s pulse + 5 s park wait]). Camera acquisition
waits until the actual UTC slot; if the recorder starts too late to
complete both wipes, it skips that slot and schedules the next one.
GPIO or scheduling delays may still cause a late capture; the recorder
logs a warning if it exceeds one second. The `--once` diagnostic mode
wipes and captures immediately without waiting for a UTC slot.
Actual capture timestamps are recorded in each observation manifest.

## Pre-deployment verification

1. Preserve `/opt/polstation/current` pointing at its locked release.
2. Fit and inspect the pull-down with the **Pi and 12 V wiper supply
   isolated**, then observe relay status on power-up and reboot.
3. Run `python -m pytest -q tests/test_wiper.py tests/test_recording.py`
   in the development checkout. These tests use fake GPIO; they do not
   energize the wiper.
4. Configure a writable working directory for the `polstation` service;
   `lgpio` fails when its process starts from a read-only release directory.
   Use the validated systemd override:
   `RuntimeDirectory=polstation-recorder`,
   `RuntimeDirectoryMode=0700`,
   `WorkingDirectory=/run/polstation-recorder`.
   Check `systemctl cat polstation-observation-recorder.service` for
   user, `PrivateDevices`, `DevicePolicy` and other sandbox restrictions,
   and `id polstation` for GPIO device permission groups.
5. Test GPIO17 OFF initialization with a staged, isolated release
   **as user polstation**, and then observe one supervised two-wipe cycle.
6. Deploy a staged recorder release separately from the existing
   dashboard; verify that camera data, telemetry and recorder service
   continue uninterrupted.

The wiper relay is *not* driven by the dashboard or sensor collectors.
