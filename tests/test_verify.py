"""Unit tests for offline verification and CLI argument parsing."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from t2_kali.bootloader import render_refind_linux_conf
from t2_kali.cli import build_parser, main
from t2_kali.config import DEFAULT_BOOT_PARAMS
from t2_kali.system import CommandRunner
from t2_kali.verify import format_verification_report, verify_target_root


class TestVerifyAndCLI(unittest.TestCase):
    def _build_mock_kali_root(self, root: Path) -> None:
        (root / "etc" / "modules-load.d").mkdir(parents=True)
        (root / "etc" / "default").mkdir(parents=True)
        (root / "boot").mkdir(parents=True)
        (root / "lib" / "modules" / "7.4.0-1-t2-forky").mkdir(parents=True)
        (root / "lib" / "firmware" / "brcm").mkdir(parents=True)
        (root / "lib" / "firmware" / "amdgpu").mkdir(parents=True)

        (root / "etc" / "os-release").write_text(
            'ID=kali\nPRETTY_NAME="Kali GNU/Linux Rolling"\n',
            encoding="utf-8",
        )
        (root / "boot" / "vmlinuz-7.4.0-1-t2-forky").write_bytes(b"kernel")
        (root / "boot" / "initrd.img-7.4.0-1-t2-forky").write_bytes(b"initrd")
        (root / "etc" / "modules-load.d" / "t2.conf").write_text("t2bce_vhci\n", encoding="utf-8")
        (root / "lib" / "firmware" / "brcm" / "brcmfmac4364b3-pcie.apple,bali.bin").write_bytes(b"fw")
        (root / "lib" / "firmware" / "amdgpu" / "navi14_sos.bin").write_bytes(b"gpu")
        (root / "boot" / "refind_linux.conf").write_text(
            render_refind_linux_conf("1111-2222", DEFAULT_BOOT_PARAMS),
            encoding="utf-8",
        )
        (root / "etc" / "default" / "grub").write_text(
            'GRUB_CMDLINE_LINUX_DEFAULT="quiet intel_iommu=on iommu=pt pm_async=off"\n',
            encoding="utf-8",
        )

    def test_verify_target_root_all_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._build_mock_kali_root(root)
            runner = CommandRunner(dry_run=False)

            fake_lsinitrd = type(
                "Proc",
                (),
                {
                    "returncode": 0,
                    "stdout": (
                        "usr/lib/modules/7.4.0-1-t2-forky/kernel/t2bce_core.ko\n"
                        "usr/lib/firmware/amdgpu/navi14_sos.bin\n"
                    ),
                },
            )()
            with patch.object(runner, "run", return_value=fake_lsinitrd):
                checks = verify_target_root(root, runner)

            self.assertTrue(all(c.passed for c in checks), format_verification_report(checks))
            report = format_verification_report(checks)
            self.assertIn("[PASS] T2 kernel installed", report)
            self.assertIn("[PASS] Initramfs AMD GPU firmware", report)

    def test_cli_parser_defaults(self) -> None:
        parser = build_parser()
        args = parser.parse_args(["patch", "/dev/sda1", "--dry-run"])
        self.assertEqual(args.command, "patch")
        self.assertEqual(args.partition, Path("/dev/sda1"))
        self.assertEqual(args.codename, "testing")
        self.assertTrue(args.dry_run)

    def test_cli_inspect_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._build_mock_kali_root(root)
            rc = main(["inspect", str(root)])
            self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
