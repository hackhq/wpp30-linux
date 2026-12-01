#!/usr/bin/python3
"""Verification tests for Arch / Omarchy split packaging."""

import os
import pathlib
import subprocess
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
BUILD_ARCH = REPO_ROOT / "packaging" / "build-arch.sh"
ARCH_DIR = REPO_ROOT / "packaging" / "arch"

SUBPKGS = {
    "wpp30-byod": {
        "src": "byod",
        "depends": ["python", "systemd"],
        "backup": [],
    },
    "wpp30-tools": {
        "src": "tools",
        "depends": ["python", "systemd", "polkit", "wpp30-byod={ver}"],
        "backup": [],
    },
    "wpp30-indicator": {
        "src": "indicator",
        "depends": ["python", "python-gobject", "gtk3", "libayatana-appindicator", "wpp30-tools={ver}"],
        "backup": ["etc/xdg/autostart/io.github.xezpeleta.Wpp30Indicator.desktop"],
    },
}


def run_cmd(cmd, cwd=REPO_ROOT, env=None):
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=merged_env,
        text=True,
        capture_output=True,
        check=False,
    )


def tar_list(archive_path):
    res = run_cmd(["bsdtar", "-tvf", str(archive_path)])
    if res.returncode != 0:
        raise AssertionError(f"bsdtar -tvf failed: {res.stderr}")
    entries = {}
    for line in res.stdout.splitlines():
        parts = line.split()
        if not parts:
            continue
        mode = parts[0]
        name = parts[-1].lstrip("./")
        entries[name] = mode
    return entries


def tar_read(archive_path, member):
    res = run_cmd(["bsdtar", "-xOf", str(archive_path), member])
    if res.returncode != 0:
        raise AssertionError(f"bsdtar -xOf {member} failed: {res.stderr}")
    return res.stdout


class ArchPackagingTests(unittest.TestCase):
    def test_build_arch_default_version_and_contents(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            res = run_cmd([str(BUILD_ARCH)], env={"DIST_DIR": tmpdir})
            self.assertEqual(res.returncode, 0, f"build-arch.sh failed:\n{res.stdout}\n{res.stderr}")

            dist = pathlib.Path(tmpdir)
            for pkg, meta in SUBPKGS.items():
                archive = dist / f"{pkg}-1.0.0-1-any.pkg.tar.zst"
                self.assertTrue(archive.is_file(), f"Missing {archive}")

                entries = tar_list(archive)
                for name in entries:
                    self.assertNotIn("__pycache__", name)
                    self.assertFalse(name.endswith(".pyc"), f"Unexpected .pyc in {pkg}: {name}")

                src_root = REPO_ROOT / "packaging" / meta["src"] / "root"
                for src_file in src_root.rglob("*"):
                    if src_file.is_file() and "__pycache__" not in src_file.parts and not src_file.name.endswith(".pyc"):
                        rel = src_file.relative_to(src_root).as_posix()
                        self.assertIn(rel, entries, f"{rel} missing from {pkg}")
                        is_exec = os.access(src_file, os.X_OK)
                        expected_mode = "-rwxr-xr-x" if is_exec else "-rw-r--r--"
                        self.assertEqual(
                            entries[rel],
                            expected_mode,
                            f"Permission mismatch for {rel} in {pkg}: {entries[rel]} != {expected_mode}",
                        )

                self.assertIn(f"usr/share/doc/{pkg}/README", entries)
                self.assertIn(f"usr/share/licenses/{pkg}/LICENSE", entries)

                pkginfo = tar_read(archive, ".PKGINFO")
                pkginfo_lines = pkginfo.splitlines()
                self.assertIn("arch = any", pkginfo_lines)
                self.assertIn("license = GPL-3.0-or-later", pkginfo_lines)
                self.assertIn(f"conflict = yealink-{pkg}", pkginfo_lines)
                self.assertIn(f"replaces = yealink-{pkg}", pkginfo_lines)
                for dep in meta["depends"]:
                    self.assertIn(f"depend = {dep.format(ver='1.0.0')}", pkginfo_lines)
                for bkp in meta["backup"]:
                    self.assertIn(f"backup = {bkp}", pkginfo_lines)

                install_script = tar_read(archive, ".INSTALL")
                self.assertIn("post_install()", install_script)
                self.assertIn("post_upgrade()", install_script)
                self.assertIn("post_remove()", install_script)
                self.assertIn("udevadm control --reload", install_script)

            # Ensure packaging/arch/ stays clean of makepkg build artifacts
            leftovers = [
                p.name
                for p in ARCH_DIR.iterdir()
                if p.name in ("pkg", "src") or ".pkg.tar." in p.name
            ]
            self.assertEqual(leftovers, [], f"Leftover artifacts in packaging/arch: {leftovers}")

    def test_build_arch_custom_version(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            res = run_cmd(
                [str(BUILD_ARCH)],
                env={"VERSION": "1.2.3", "PKGREL": "2", "DIST_DIR": tmpdir},
            )
            self.assertEqual(res.returncode, 0, f"build-arch.sh failed:\n{res.stdout}\n{res.stderr}")

            dist = pathlib.Path(tmpdir)
            for pkg in SUBPKGS:
                archive = dist / f"{pkg}-1.2.3-2-any.pkg.tar.zst"
                self.assertTrue(archive.is_file(), f"Missing {archive}")

            tools_pkginfo = tar_read(dist / "wpp30-tools-1.2.3-2-any.pkg.tar.zst", ".PKGINFO").splitlines()
            self.assertIn("depend = wpp30-byod=1.2.3", tools_pkginfo)

            ind_pkginfo = tar_read(dist / "wpp30-indicator-1.2.3-2-any.pkg.tar.zst", ".PKGINFO").splitlines()
            self.assertIn("depend = wpp30-tools=1.2.3", ind_pkginfo)

    def test_build_arch_rejects_invalid_version(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            res = run_cmd(
                [str(BUILD_ARCH)],
                env={"VERSION": "1.0.0-rc1", "DIST_DIR": tmpdir},
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertTrue(res.stderr.strip(), "Expected an error message on stderr")

    def test_makepkg_printsrcinfo(self):
        res = run_cmd(["makepkg", "--printsrcinfo"], cwd=ARCH_DIR)
        self.assertEqual(res.returncode, 0, f"makepkg --printsrcinfo failed:\n{res.stderr}")
        self.assertIn("pkgbase = wpp30-linux", res.stdout)
        for pkg in SUBPKGS:
            self.assertIn(f"pkgname = {pkg}", res.stdout)

    def test_shellcheck_and_syntax(self):
        res = run_cmd(["shellcheck", str(BUILD_ARCH)])
        self.assertEqual(res.returncode, 0, f"shellcheck build-arch.sh:\n{res.stdout}\n{res.stderr}")

        install_files = [str(ARCH_DIR / f"{pkg}.install") for pkg in SUBPKGS]
        res = run_cmd(["shellcheck", "-s", "sh", *install_files])
        self.assertEqual(res.returncode, 0, f"shellcheck .install:\n{res.stdout}\n{res.stderr}")

        res = run_cmd(["bash", "-n", str(ARCH_DIR / "PKGBUILD")])
        self.assertEqual(res.returncode, 0, f"bash -n PKGBUILD:\n{res.stderr}")


if __name__ == "__main__":
    unittest.main()
