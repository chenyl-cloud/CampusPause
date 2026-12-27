import json
import hashlib
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch


class Bootstrap(unittest.TestCase):
    def test_pinned_metadata_only_then_reuse_without_network(self):
        from scripts.prepare_data import prepare
        from energy import source

        listing = [
            dict(name=f"{i:03}.csv", type="file", path=f"{source.FOLDER}/{i:03}.csv", sha=f"{i:040x}")
            for i in range(165)
        ]
        data = json.dumps(listing).encode()
        pinned = hashlib.sha256(source.canonical(source.reduced_manifest(listing))).hexdigest()
        with (
            TemporaryDirectory() as tmp,
            patch.object(source, "META", Path(tmp)),
            patch.object(source, "SPLIT_SHA256", pinned),
        ):
            with patch.object(source, "_request", return_value=data) as get:
                self.assertEqual(prepare(), 132)
                get.assert_called_once_with(source.DIRECTORY_URL)
                self.assertEqual(prepare(offline=True), 132)
                get.assert_called_once()
            with self.assertRaises(PermissionError):
                source.acquire(source.access()[1][0], Path(tmp))
            (Path(tmp) / "split.json").write_bytes(b"invalid")
            with self.assertRaises(ValueError):
                prepare(offline=True)

    def test_unknown_metadata_never_becomes_a_manifest(self):
        from scripts.prepare_data import prepare
        from energy import source

        with TemporaryDirectory() as tmp, patch.object(source, "META", Path(tmp)):
            with self.assertRaises(FileNotFoundError):
                prepare(offline=True)
            with patch.object(source, "_request", return_value=b"[]"), self.assertRaises(ValueError):
                prepare()
            self.assertEqual(list(Path(tmp).iterdir()), [])
