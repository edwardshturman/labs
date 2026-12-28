"""Run with python3 scripts/test_scene.py. No original assets required."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from asset_inputs import input_file


class InputTests(unittest.TestCase):
    def test_mixed_case(self):
        with tempfile.TemporaryDirectory() as folder:
            photo = Path(folder) / "Front.JPG"
            photo.touch()
            self.assertEqual(input_file(Path(folder) / "front.jpg"), str(photo))

    def test_missing_input(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(FileNotFoundError, "lab.glb"):
                input_file(Path(folder) / "lab.glb")

    def test_ambiguous_case(self):
        # Simulate distinct entries on case-insensitive filesystems too.
        files = [Path("lab.glb"), Path("LAB.GLB")]
        with patch.object(Path, "iterdir", return_value=files), patch.object(Path, "is_file", return_value=True):
            with self.assertRaisesRegex(ValueError, "Ambiguous input"):
                input_file(files[0])


if __name__ == "__main__":
    unittest.main()
