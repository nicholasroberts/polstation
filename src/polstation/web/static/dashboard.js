'use strict';
const cards = new Map();
const scenario = document.querySelector('#scenario');
const error = document.querySelector('#error');
let sequence = 0;
let lastSuccess = 0;
let activeController;

function markUnavailable(message) {
  error.hidden = false;
  error.textContent = message;
  document.querySelector('#connection').textContent = 'Dashboard image connection unavailable';
  cards.forEach(card => {
    card.dataset.state = 'unavailable';
    card.querySelector('.badge').textContent = 'Unavailable';
    card.querySelector('.age').textContent = 'Unknown';
    card.querySelector('.overlay').hidden = false;
    card.querySelector('.overlay').textContent = card.querySelector('img').getAttribute('src') ? 'Connection unavailable · last image retained' : 'Connection unavailable · no image received';
  });
}
function renderPolarization(data, hardware) {
  const section = document.querySelector('#polarization');
  section.hidden = !hardware;
  if (!hardware) return;
  const polarization = data.polarization || {state: 'unavailable', error: 'No polarization preview received'};
  const live = polarization.state === 'live';
  const warning = document.querySelector('#polarization-warning');
  warning.textContent = polarization.correction_method === 'provisional_instrument_matrix'
    ? `Central circular ROI only · outside masked · software-parallel capture requests · exposure synchronization unverified · spatially unregistered · provisional instrument matrix (${polarization.calibration_id || 'calibration ID unavailable'}) · bounded scalar dark model · per-pixel dark/flat uncorrected`
    : polarization.relative_sensitivity_corrected
      ? `Central circular ROI only · outside masked · software-parallel capture requests · exposure synchronization unverified · spatially unregistered · relative sensitivity normalized (${polarization.calibration_id || 'calibration ID unavailable'}) · dark/flat uncorrected`
      : 'Central circular ROI only · outside masked · software-parallel capture requests · exposure synchronization unverified · spatially unregistered · radiometrically uncalibrated';
  document.querySelector('#polarization-status').textContent = live ? (data.mode === 'recorded-observations' ? 'From latest completed observation · updates every 10 min' : 'Diagnostic maps updating') : polarization.state === 'stale' ? 'Derived maps are stale' : polarization.error || 'Derived maps unavailable';
  for (const [kind, label] of [['dolp', 'DoLP'], ['aop', 'AoP']]) {
    const image = document.querySelector(`#${kind}-preview`);
    const legend = document.querySelector(`#${kind}-legend`);
    const preview = polarization[`${kind}_preview_png`];
    const scale = polarization[`${kind}_legend_png`];
    if (preview) {
      const key = `${data.observation_id || ''}:${kind}`;
      if (image.dataset.imageKey !== key || !image.getAttribute('src')) {
        image.src = `data:image/png;base64,${preview}`;
        image.dataset.imageKey = key;
      }
    } else { image.removeAttribute('src'); delete image.dataset.imageKey; }
    if (scale) legend.src = `data:image/png;base64,${scale}`;
    else legend.removeAttribute('src');
    image.hidden = !preview;
    legend.hidden = !scale;
    const overlay = image.parentElement.querySelector('.derived-overlay');
    overlay.hidden = live;
    overlay.textContent = polarization.state === 'stale' ? `${label} preview is stale` : `${label} unavailable · ${polarization.error || 'waiting for configured camera frames'}`;
  }
}
function displayNumber(value, digits, unit) {
  return Number.isFinite(value) ? `${value.toFixed(digits)} ${unit}` : '—';
}
function sensorBadge(card, sensor, fault = false) {
  const badge = card.querySelector('.sensor-badge');
  card.dataset.state = fault ? 'fault' : sensor.state;
  badge.textContent = fault ? 'Fault reported' : sensor.state === 'live' ? '● Live' : sensor.state === 'stale' ? 'Stale' : 'Unavailable';
}
function sampleAge(sensor) {
  return Number.isFinite(sensor.age_seconds) ? `Sample age · ${sensor.age_seconds.toFixed(1)} s` : 'No current sample';
}
function elapsed(seconds) {
  if (!Number.isFinite(seconds)) return 'Never';
  const whole = Math.max(0, Math.floor(seconds));
  const days = Math.floor(whole / 86400);
  const hours = Math.floor((whole % 86400) / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const secs = whole % 60;
  if (days) return `${days}d ${hours}h`;
  if (hours) return `${hours}h ${minutes}m`;
  if (minutes) return `${minutes}m ${secs}s`;
  return `${secs}s`;
}
function renderRecorder(data) {
  const recorder = data.recorder || {state: 'unavailable'};
  const active = ['waiting', 'wiping', 'capturing'].includes(recorder.state);
  const labels = {
    waiting: 'Armed', wiping: 'Wiping', capturing: 'Capturing', complete: 'Complete',
    failed: 'Fault', low_disk: 'Paused', stopped: 'Stopped',
    stale: 'Stale', unavailable: 'Off'
  };
  document.querySelector('#recording-state').textContent = labels[recorder.state] || recorder.state;
  let note = 'not started';
  if (recorder.state === 'capturing') note = 'three raw frames';
  else if (recorder.state === 'wiping') note = 'two self-parking wipes before exposure';
  else if (recorder.state === 'waiting' && Number.isFinite(recorder.time_until_next_acquisition_seconds)) note = `${recorder.last_attempt_state === 'failed' ? 'last failed · ' : ''}next in ${elapsed(recorder.time_until_next_acquisition_seconds)}`;
  else if (recorder.state === 'failed') note = recorder.last_error || 'last attempt failed';
  else if (recorder.state === 'low_disk') note = 'low disk · no deletion';
  else if (recorder.state === 'stale') note = `last reported ${recorder.reported_state || 'unknown'}`;
  else if (recorder.state === 'complete') note = 'one-shot finished';
  document.querySelector('#recording-note').textContent = note;
  document.querySelector('#last-acquisition').textContent = elapsed(recorder.time_since_last_acquisition_seconds);
  document.querySelector('#last-acquisition-note').textContent = recorder.last_acquisition_at_utc
    ? new Date(recorder.last_acquisition_at_utc).toISOString().replace('T', ' ').replace(/\.\d{3}Z$/, ' UTC')
    : 'no completed observation';
  return active;
}
function renderSensors(data, hardware) {
  const section = document.querySelector('#telemetry');
  section.hidden = !hardware;
  if (!hardware) return;
  const sensors = data.sensors || {};
  const environment = sensors.bme280 || {state: 'unavailable', values: {}};
  const env = environment.values || {};
  const environmentCard = document.querySelector('#environment-card');
  sensorBadge(environmentCard, environment);
  document.querySelector('#env-temperature').textContent = displayNumber(env.temperature_c, 1, '°C');
  document.querySelector('#env-humidity').textContent = displayNumber(env.humidity_percent, 1, '%RH');
  document.querySelector('#env-pressure').textContent = displayNumber(env.pressure_hpa, 1, 'hPa');
  document.querySelector('#environment-age').textContent = sampleAge(environment);
  document.querySelector('#telemetry-status').textContent =
    environment.state === 'live' ? 'BME280 live · read-only' : 'BME280 unavailable';

}
function render(data) {
  const recorded = data.mode === 'recorded-observations';
  const hardware = recorded || data.mode === 'hardware-preview';
  const recordingActive = renderRecorder(data);
  document.querySelector('#scenario-control').hidden = hardware;
  if (recorded) {
    document.querySelector('.toolbar h2').textContent = 'Latest recorded camera images';
    document.querySelector('.header-note').textContent = 'SKY POLARIZATION INSTRUMENT · RECORDER';
  }
  document.querySelector('#banner-title').textContent = recorded && recordingActive ? 'TIMED RAW RECORDING ACTIVE · RECORDED IMAGES' : recordingActive ? 'TIMED RAW RECORDING ACTIVE' : hardware ? 'HARDWARE PREVIEW — not recording' : 'DEMO — no cameras connected';
  document.querySelector('#banner-detail').textContent = recorded ? 'Latest completed 10-minute Mono12 acquisition, displayed read-only. Raw scientific files remain unchanged.' : recordingActive ? 'Immutable Mono12 observation bundles are being scheduled independently. Software-parallel exposure synchronization is unverified.' : hardware ? 'Real camera frames. Software-parallel requests, synchronization unverified, and not saved as observations.' : 'All images and camera values are simulated. No scientific data is recorded.';
  document.querySelector('#source-label').textContent = recorded ? 'Latest recorded observation' : recordingActive ? 'Recorder owns cameras' : hardware ? 'Vimba X · real cameras' : 'Simulation';
  const channelCount = Number.isInteger(data.configured_camera_count) ? data.configured_camera_count : data.cameras.length;
  document.querySelector('#channel-count').textContent = String(channelCount).padStart(2, '0');
  document.querySelector('#footer-status').textContent = recorded ? 'Allied Vision Mako G-223B × 3 · recorded Mono12 thumbnails' : hardware ? 'Allied Vision Mako G-223B × 3 · live diagnostic' : 'Allied Vision Mako G-223B × 3 · simulated';
  renderSensors(data, hardware);
  const currentIds = new Set(data.cameras.map(camera => camera.id));
  cards.forEach((card, id) => { if (!currentIds.has(id)) { card.remove(); cards.delete(id); } });
  data.cameras.forEach((camera, index) => {
    let card = cards.get(camera.id);
    if (!card) {
      card = document.querySelector('#camera-template').content.firstElementChild.cloneNode(true);
      cards.set(camera.id, card);
      document.querySelector('#cameras').append(card);
    }
    card.dataset.state = camera.state;
    card.querySelector('.channel').textContent = `CHANNEL ${String(index + 1).padStart(2, '0')}`;
    card.querySelector('h3').textContent = camera.id.replaceAll('_', ' ');
    card.querySelector('.badge').textContent = recorded && camera.state === 'recorded' ? '● Recorded' : camera.state === 'live' ? `● Live${camera.simulated ? ' · demo' : ''}` : camera.state === 'stale' ? `Stale${camera.simulated ? ' · demo' : ''}` : 'Disconnected';
    card.querySelector('.model').textContent = `${camera.model}${camera.simulated ? ' · simulated source' : ` · ${camera.pixel_format || 'format unknown'}`}`;
    card.querySelector('.exposure').textContent = Number.isFinite(camera.exposure_us) ? `${(camera.exposure_us / 1000).toFixed(1)} ms` : '—';
    card.querySelector('.gain').textContent = Number.isFinite(camera.gain_db) ? `${camera.gain_db.toFixed(1)} dB` : '—';
    card.querySelector('.focus').textContent = Number.isFinite(camera.focus_metric) ? `${camera.focus_metric.toFixed(1)} DN²` : '—';
    card.querySelector('.age').textContent = camera.age_seconds === null ? '—' : `${camera.age_seconds.toFixed(1)} s`;
    card.querySelector('.frame').textContent = camera.frame_number === null ? '—' : String(camera.frame_number).padStart(6, '0');
    card.querySelector('time').textContent = camera.captured_at_utc ? new Date(camera.captured_at_utc).toISOString().replace('T', ' ').replace(/\.\d{3}Z$/, ' UTC') : 'No frame available';
    const img = card.querySelector('img');
    // Preview payloads are displayed as images, never injected into the document DOM.
    const preview = camera.preview_svg || camera.preview_png;
    if (camera.preview_svg) img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(camera.preview_svg)}`;
    else if (camera.preview_png) {
      const imageKey = `${data.observation_id || ''}:${camera.id}`;
      if (img.dataset.imageKey !== imageKey) {
        img.src = `data:image/png;base64,${camera.preview_png}`;
        img.dataset.imageKey = imageKey;
      }
    }
    else img.removeAttribute('src');
    img.hidden = !preview;
    img.style.display = preview ? 'block' : 'none';
    const overlay = card.querySelector('.overlay');
    overlay.hidden = camera.state === 'live' || camera.state === 'recorded';
    overlay.textContent = camera.state === 'stale' ? 'Stale frame' : 'No current preview';
  });
  renderPolarization(data, hardware);
  return recordingActive;
}
async function refresh() {
  const ticket = ++sequence;
  if (activeController) activeController.abort();
  const controller = new AbortController();
  activeController = controller;
  const timeout = setTimeout(() => controller.abort(), 4000);
  try {
    const response = await fetch(`/api/previews?scenario=${encodeURIComponent(scenario.value)}`, {signal:controller.signal, cache:'no-store'});
    if (!response.ok) throw new Error('Preview request failed');
    const data = await response.json();
    if (ticket !== sequence) return;
    if (!['demo', 'hardware-preview', 'recorded-observations'].includes(data.mode) || !Array.isArray(data.cameras)) throw new Error('Invalid preview response');
    const recordingActive = render(data);
    if (data.error && !recordingActive) throw new Error(data.error);
    lastSuccess = Date.now();
    error.hidden = true;
    document.querySelector('#connection').textContent = data.mode === 'recorded-observations' ? `Latest completed observation · ${data.observation_id || 'awaiting first capture'} · updates automatically` : recordingActive ? 'Timed recorder owns the cameras · diagnostic previews may be unavailable' : data.mode === 'hardware-preview' ? `${data.cameras.length} real camera previews · software-parallel · synchronization unverified` : scenario.value === 'live' ? 'Three simulated feeds · refreshing every second' : 'Fault demonstration · camera 2 frozen, camera 3 disconnected';
  } catch (_) {
    if (ticket === sequence) markUnavailable('Cannot reach the preview source. Displayed frames are no longer live. Reconnecting automatically…');
  } finally {
    clearTimeout(timeout);
    if (ticket === sequence) setTimeout(refresh, 10000);
  }
}
scenario.addEventListener('change', () => { if (activeController) activeController.abort(); });
setInterval(() => {
  document.querySelector('#clock').textContent = new Date().toLocaleTimeString();
  if (lastSuccess && Date.now() - lastSuccess > 30000) markUnavailable('Preview updates have stopped. Displayed frames are no longer live.');
}, 1000);
refresh();
