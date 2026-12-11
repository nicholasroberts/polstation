"""Read-only most-recent completed scientific observation for the web dashboard.

Never imports or opens the camera SDK; raw captures remain immutable.
"""
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
from threading import Lock

from polstation.cameras.preview import FilePreviewSource, _polarization_snapshot
from polstation.polarization.preview import encode_png


def _thumbnail(path, width, height, *, max_width=640, max_height=400, return_pixels=False):
    """Decode documented little-endian Mono12-in-16-bit pixels, for display only."""
    if not (1 <= width <= 10000 and 1 <= height <= 10000):
        raise ValueError("invalid recorded image dimensions")
    if path.stat().st_size != width * height * 2:
        raise ValueError("raw size does not match recorded dimensions")
    step = max(1, (width + max_width - 1) // max_width,
               (height + max_height - 1) // max_height)
    out_width = (width + step - 1) // step
    out_height = (height + step - 1) // step
    pixels = bytearray(out_width * out_height)
    # Downsample the original raw data without changing it on disk.
    with path.open("rb") as stream:
        for out_y, y in enumerate(range(0, height, step)):
            stream.seek(y * width * 2)
            row = stream.read(width * 2)
            if len(row) != width * 2:
                raise ValueError("incomplete raw frame")
            for out_x, x in enumerate(range(0, width, step)):
                offset = 2 * x
                dn = row[offset] | (row[offset + 1] << 8)
                pixels[out_y * out_width + out_x] = min(255, dn >> 4)
    png = base64.b64encode(encode_png(bytes(pixels), out_width, out_height)).decode("ascii")
    return (png, out_width, out_height, bytes(pixels)) if return_pixels else png


class RecordedObservationSource(FilePreviewSource):
    """Expose three cached display thumbnails from the last completed observation."""

    mode = "recorded-observations"

    def __init__(self, config):
        super().__init__(config)
        self.data_root = Path(config["storage"]["data_root"]).resolve()
        self.cameras = list(config["cameras"])
        self.config = config
        self._lock = Lock()
        self._cached_id = None
        self._cached_cameras = None
        self._cached_polarization = None

    def _recorded_cameras(self, recorder):
        relative = recorder.get("last_observation_relative_path")
        observation_id = recorder.get("last_observation_id")
        if not relative or not observation_id:
            return [], "No completed observation yet"
        # Only resolve paths supplied by the recorder state, beneath data_root.
        observation_dir = (self.data_root / relative).resolve()
        if not observation_dir.is_relative_to(self.data_root):
            raise ValueError("observation path escapes scientific data root")
        manifest = json.loads((observation_dir / "manifest.json").read_text())
        if manifest.get("complete") is not True or manifest.get("observation_id") != observation_id:
            raise ValueError("observation manifest is incomplete or mismatched")
        if manifest.get("raw_format", {}).get("pixel_format") != "Mono12":
            raise ValueError("unsupported recorded pixel format")
        if manifest.get("raw_format", {}).get("byte_order") != "little-endian":
            raise ValueError("unsupported recorded byte order")
        frames = manifest["capture"]["frames"]
        by_id = {item["camera_id"]: item for item in frames}
        if len(by_id) != len(frames):
            raise ValueError("duplicate recorded camera IDs")
        results = []
        sampled = {}
        exposure_us = manifest['capture'].get('exposure_requested_us')
        for camera in self.cameras:
            camera_id = camera["id"]
            frame = by_id[camera_id]
            if frame.get("status") != "complete" or frame.get("pixel_format") != "Mono12":
                raise ValueError(f"incomplete frame for {camera_id}")
            relative_raw = Path(frame["relative_path"])
            raw_path = (observation_dir / relative_raw).resolve()
            if not raw_path.is_relative_to(observation_dir):
                raise ValueError("raw file path escapes observation")
            captured = frame.get("capture_completed_at_utc") or manifest["completed_at_utc"]
            png, sample_width, sample_height, pixels = _thumbnail(raw_path, int(frame["width"]), int(frame["height"]), return_pixels=True)
            sampled[camera_id] = (sample_width, sample_height, pixels)
            results.append({
                "id": camera_id,
                "model": frame.get("model", "Mako"),
                "state": "recorded",
                "pixel_format": "Mono12 (recorded)",
                "exposure_us": frame.get("exposure_readback_us") or manifest["capture"].get("exposure_requested_us"),
                "gain_db": frame.get("gain_db"),
                "focus_metric": None,
                "age_seconds": None,
                "frame_number": frame.get("frame_id"),
                "captured_at_utc": captured,
                "preview_png": png,
            })
        polarization = _polarization_snapshot(self.config, sampled, exposure_us)
        return results, polarization, None

    def snapshot(self, scenario="live"):
        if scenario != "live":
            raise ValueError("recorded observation mode has no demonstration scenarios")
        now = datetime.now(timezone.utc)
        recorder = self._recorder_snapshot(now)
        observation_id = recorder.get("last_observation_id")
        with self._lock:
            if observation_id != self._cached_id or self._cached_cameras is None:
                try:
                    cameras, polarization, error = self._recorded_cameras(recorder)
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    cameras, polarization, error = [], None, f"Recorded images unavailable: {exc}"
                # Retry failed reads on the next poll; keep last successful images.
                if error is None:
                    self._cached_id, self._cached_cameras = observation_id, cameras
                    self._cached_polarization = polarization
                else:
                    return {
                        "schema_version": 1, "mode": self.mode,
                        "cameras": self._cached_cameras or [],
                        "configured_camera_count": len(self.cameras),
                        "recorder": recorder, "sensors": self._sensor_snapshot(now),
                        "error": error,
                        "polarization": self._cached_polarization or {"state": "unavailable", "error": error},
                    }
            cameras = [dict(camera) for camera in self._cached_cameras]
        for camera in cameras:
            captured = camera.get("captured_at_utc")
            camera["age_seconds"] = max(
                0, (now - datetime.fromisoformat(captured)).total_seconds()
            ) if captured else None
        return {
            "schema_version": 1, "mode": self.mode,
            "cameras": cameras, "configured_camera_count": len(self.cameras),
            "recorder": recorder, "sensors": self._sensor_snapshot(now),
            "observation_id": self._cached_id, "error": None,
            "polarization": self._cached_polarization or {"state": "unavailable"},
        }
