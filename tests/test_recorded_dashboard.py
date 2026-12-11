"""Latest recorded images are rendered read-only, without opening cameras."""
import json
from pathlib import Path
import struct

from polstation.web.recorded import RecordedObservationSource, _thumbnail


def test_mono12_thumbnail_is_png_and_does_not_modify_raw(tmp_path):
    raw = tmp_path / "camera.mono12.raw"
    original = struct.pack("<4H", 0, 16, 2048, 4095)
    raw.write_bytes(original)
    import base64
    png = base64.b64decode(_thumbnail(raw, 2, 2))
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert raw.read_bytes() == original


def test_recorded_source_reads_last_complete_observation(tmp_path):
    data_root = tmp_path / "data"
    state_root = tmp_path / "state"
    folder = data_root / "2026/12/11/obs-test"
    (folder / "raw").mkdir(parents=True)
    state_root.mkdir()
    cameras = [{"id": f"CAM{i}", "polarizer_angle_deg": angle, "preview_relative_gain": 1.0} for i, angle in enumerate((0, 45, 90))]
    frames = []
    for index, camera in enumerate(cameras, 1):
        name = f"raw/camera-{index:02d}.attempt-001.mono12.raw"
        (folder / name).write_bytes(struct.pack("<4H", 0, 100, 200, 400))
        frames.append({
            "camera_id": camera["id"], "status": "complete",
            "pixel_format": "Mono12", "relative_path": name,
            "width": 2, "height": 2, "exposure_readback_us": 211,
            "capture_completed_at_utc": "2026-12-11T15:30:01+00:00",
        })
    (folder / "manifest.json").write_text(json.dumps({
        "complete": True, "observation_id": "obs-test",
        "raw_format": {"pixel_format": "Mono12", "byte_order": "little-endian"},
        "capture": {"frames": frames, "exposure_requested_us": 211},
        "completed_at_utc": "2026-12-11T15:30:01+00:00",
    }))
    (state_root / "observation-recorder.json").write_text(json.dumps({
        "mode": "observation-recorder", "state": "waiting",
        "last_observation_id": "obs-test",
        "last_observation_relative_path": "2026/12/11/obs-test",
        "last_acquisition_at_utc": "2026-12-11T15:30:01+00:00",
        "updated_at_utc": "2026-12-11T15:31:30+00:00",
    }))
    config = {"storage": {"data_root": str(data_root), "state_root": str(state_root)},
              "cameras": cameras, "dashboard": {"stale_after_seconds": 180},
              "provenance": {"calibration_id": "test-calibration"},
              "polarization_preview": {"instrument_matrix": None}}
    source = RecordedObservationSource(config)
    first = source.snapshot()
    assert first["mode"] == "recorded-observations"
    assert first["observation_id"] == "obs-test"
    assert len(first["cameras"]) == 3
    assert all(c["preview_png"] and c["state"] == "recorded"
               for c in first["cameras"])
    assert first["polarization"]["state"] == "live"
    assert first["polarization"]["dolp_preview_png"]
    assert first["polarization"]["aop_preview_png"]
    assert source.snapshot()["cameras"][0]["preview_png"] == first["cameras"][0]["preview_png"]
