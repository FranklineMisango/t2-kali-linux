"""Unit tests for T2 kernel detection, APT sources, and initramfs module merging."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from t2_kali.config import LEGACY_BCE_MODULES, SPLIT_BCE_MODULES
from t2_kali.kernel import (
    detect_bce_module_family,
    find_latest_t2_kernel,
    merge_initramfs_modules,
    render_t2_sources_list,
)
from t2_kali.system import SystemError


class TestKernel(unittest.TestCase):
    def test_render_t2_sources_list(self) -> None:
        content = render_t2_sources_list("testing")
        self.assertIn("https://adityagarg8.github.io/t2-ubuntu-repo ./", content)
        self.assertIn(
            "https://github.com/AdityaGarg8/t2-ubuntu-repo/releases/download/testing ./",
            content,
        )

    def test_find_latest_t2_kernel_uses_version_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mods = root / "lib" / "modules"
            for name in (
                "7.1.5+kali-amd64",
                "6.18.2-1-t2-trixie",
                "7.4.0-1-t2-forky",
                "7.10.0-1-t2-forky",
            ):
                (mods / name).mkdir(parents=True)
            self.assertEqual(find_latest_t2_kernel(root), "7.10.0-1-t2-forky")

    def test_detect_split_t2bce_modules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kdir = root / "lib" / "modules" / "7.4.0-1-t2-forky" / "kernel" / "drivers" / "staging"
            kdir.mkdir(parents=True)
            (kdir / "t2bce_core.ko.zst").write_bytes(b"")
            load_mod, initrd_mods = detect_bce_module_family(root, "7.4.0-1-t2-forky")
            self.assertEqual(load_mod, "t2bce_vhci")
            self.assertEqual(initrd_mods, SPLIT_BCE_MODULES)

    def test_detect_legacy_apple_bce_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kdir = root / "lib" / "modules" / "6.18.0-1-t2-trixie" / "updates"
            kdir.mkdir(parents=True)
            (kdir / "apple-bce.ko").write_bytes(b"")
            load_mod, initrd_mods = detect_bce_module_family(root, "6.18.0-1-t2-trixie")
            self.assertEqual(load_mod, "apple-bce")
            self.assertEqual(initrd_mods, LEGACY_BCE_MODULES)

    def test_detect_missing_bce_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lib" / "modules" / "7.4.0-1-t2-forky").mkdir(parents=True)
            with self.assertRaises(SystemError):
                detect_bce_module_family(root, "7.4.0-1-t2-forky")

    def test_merge_initramfs_modules_idempotent(self) -> None:
        existing = "# header\nt2bce_dma\n"
        merged = merge_initramfs_modules(existing, SPLIT_BCE_MODULES)
        self.assertEqual(merged.count("t2bce_dma"), 1)
        self.assertIn("t2bce_core\n", merged)
        self.assertIn("t2bce_vhci\n", merged)
        self.assertEqual(merge_initramfs_modules(merged, SPLIT_BCE_MODULES), merged)


if __name__ == "__main__":
    unittest.main()
