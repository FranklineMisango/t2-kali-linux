"""Unit tests for GRUB and rEFInd bootloader helpers."""

from __future__ import annotations

import unittest

from t2_kali.bootloader import merge_grub_cmdline, render_refind_linux_conf
from t2_kali.config import DEFAULT_BOOT_PARAMS


class TestBootloader(unittest.TestCase):
    def test_merge_grub_cmdline_appends_missing_params(self) -> None:
        original = (
            'GRUB_DEFAULT=0\n'
            'GRUB_CMDLINE_LINUX_DEFAULT="quiet"\n'
            'GRUB_CMDLINE_LINUX=""\n'
        )
        updated = merge_grub_cmdline(original, DEFAULT_BOOT_PARAMS)
        self.assertIn(
            'GRUB_CMDLINE_LINUX_DEFAULT="quiet intel_iommu=on iommu=pt pm_async=off"',
            updated,
        )

    def test_merge_grub_cmdline_is_idempotent(self) -> None:
        original = 'GRUB_CMDLINE_LINUX_DEFAULT="quiet intel_iommu=on iommu=pt pm_async=off"\n'
        updated = merge_grub_cmdline(original, DEFAULT_BOOT_PARAMS)
        self.assertEqual(updated, original)

    def test_merge_grub_cmdline_adds_missing_key(self) -> None:
        original = "GRUB_TIMEOUT=5\n"
        updated = merge_grub_cmdline(original, DEFAULT_BOOT_PARAMS)
        self.assertIn(
            'GRUB_CMDLINE_LINUX_DEFAULT="intel_iommu=on iommu=pt pm_async=off"',
            updated,
        )

    def test_render_refind_linux_conf(self) -> None:
        uuid = "e307d806-03c7-4816-a8be-5092fb2d91ac"
        conf = render_refind_linux_conf(uuid, DEFAULT_BOOT_PARAMS)
        self.assertIn(f"root=UUID={uuid} ro quiet intel_iommu=on iommu=pt pm_async=off", conf)
        self.assertIn(f"root=UUID={uuid} ro single intel_iommu=on iommu=pt pm_async=off", conf)


if __name__ == "__main__":
    unittest.main()
