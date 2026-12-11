"""Power latest snapshots must be readable by dashboard group, observations unchanged."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from polstation.storage.manifests import write_json


class PowerSnapshotPermissions(unittest.TestCase):
    def test_group_readable_replaced_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "latest.json"
            write_json(path, {"state": "live"}, replace=True, mode=0o640)
            self.assertEqual(path.stat().st_mode & 0o777, 0o640)
            write_json(path, {"state": "unavailable"}, replace=True, mode=0o640)
            self.assertEqual(path.stat().st_mode & 0o777, 0o640)
            self.assertEqual(json.loads(path.read_text())["state"], "unavailable")

    def test_default_manifest_mode_unmodified(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "observation.json"
            write_json(path, {"kind": "observation"})
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
