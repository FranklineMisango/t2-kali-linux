"""Unit tests for Broadcom firmware synchronization."""

from __future__ import annotations

import tarfile
import tempfile
import unittest
from pathlib import Path

from t2_kali.firmware import count_apple_firmware, sync_broadcom_firmware


class TestFirmware(unittest.TestCase):
    def test_sync_from_directory_skips_existing_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "src_brcm"
            root = base / "kali_root"
            dest = root / "lib" / "firmware" / "brcm"
            src.mkdir(parents=True)
            dest.mkdir(parents=True)

            (src / "brcmfmac4364b3-pcie.apple,bali.bin").write_bytes(b"new-apple")
            (src / "existing.bin").write_bytes(b"from-host")
            (dest / "existing.bin").write_bytes(b"original-kali")

            copied, apple_total = sync_broadcom_firmware(src, root)
            self.assertEqual(copied, 1)
            self.assertEqual(apple_total, 1)
            self.assertEqual((dest / "existing.bin").read_bytes(), b"original-kali")
            self.assertEqual(count_apple_firmware(root), 1)

    def test_sync_from_tar_archive_skips_existing_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "src_files"
            root = base / "kali_root"
            dest = root / "lib" / "firmware" / "brcm"
            src.mkdir()
            dest.mkdir(parents=True)

            fw1 = src / "brcmbt4377b3-apple,formosa.bin"
            fw2 = src / "keep.bin"
            fw1.write_bytes(b"bt-fw")
            fw2.write_bytes(b"tar-copy")
            (dest / "keep.bin").write_bytes(b"kali-copy")

            archive = base / "brcm.tar"
            with tarfile.open(archive, "w") as tar:
                tar.add(fw1, arcname=fw1.name)
                tar.add(fw2, arcname=fw2.name)

            copied, apple_total = sync_broadcom_firmware(archive, root)
            self.assertEqual(copied, 1)
            self.assertEqual(apple_total, 1)
            self.assertEqual((dest / "keep.bin").read_bytes(), b"kali-copy")


if __name__ == "__main__":
    unittest.main()
