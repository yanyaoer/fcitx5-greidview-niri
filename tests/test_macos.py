import hashlib
import io
import json
from pathlib import Path
import struct
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import build_macos as build
import install_macos as mac


class MacPlugin(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "packages"
        self.prefix = self.root / "Library/fcitx5"
        self.config = self.root / ".config/fcitx5"
        self.panel = self.config / "conf/webpanel.conf"
        self.profile = self.config / "profile"
        self.make()

    def make(self, ver="1.0.0", arch="arm64"):
        blob = struct.pack("<IIII", 0xfeedfacf, mac.CPU[arch], 0, 8) + ver.encode()
        build.package(self.out, arch, ver, blob, b"HLD1" + ver.encode())
        self.files, self.ver = mac.load_packages(self.out, arch)

    def install(self, **kwargs):
        mac.install(self.prefix, self.config, self.files, self.ver, **kwargs)

    def test_metrics_config(self):
        self.assertIn(b"Icon=fcitx-pinyin", self.files[mac.IM])
        self.assertIn(b"Configurable=False", self.files[mac.ADDON])
        build.package(self.out, "arm64", self.ver, self.files[mac.MODULE],
                      self.files[mac.DICT], metrics=True)
        self.files, self.ver = mac.load_packages(self.out, "arm64")
        for key in (mac.ADDON, mac.IM):
            self.assertIn(b"Configurable=True", self.files[key])
        prefs = self.config / "conf/hlime.conf"
        self.install()
        self.assertFalse(prefs.exists())
        prefs.write_text("Unrelated=kept\nAnonymousMetrics=True\n")
        self.install(no_metrics=True)
        self.install()
        self.assertEqual(prefs.read_text(), "AnonymousMetrics=False\nUnrelated=kept")

    def test_both_architectures_and_shared_data(self):
        data = self.out / "hlime-any.tar.bz2"
        original = data.read_bytes()
        self.make(arch="x86_64")
        self.assertEqual(original, data.read_bytes())
        self.assertEqual(set(self.files), {
            "plugin/hlime.json", "lib/fcitx5/libhlime.so", "share/hlime/hl_dict.bin",
            "share/fcitx5/addon/hlime.conf", "share/fcitx5/inputmethod/hlime.conf",
            "share/hlime/HL-NOTICE"})
        self.assertEqual(json.loads(self.files[mac.META])["input_methods"], ["hlime"])
        with self.assertRaises(ValueError):
            mac.check_module(self.files[mac.MODULE], "arm64")

    def test_fresh_check_upgrade_and_downgrade(self):
        self.install(check=True)
        self.assertFalse(self.prefix.exists())
        self.assertFalse(self.config.exists())
        self.install()
        self.assertIn("[ScrollMode]\nEnableScroll=True\nAutoExpand=True", self.panel.read_text())
        self.assertIn("DefaultIM=hlime", self.profile.read_text())
        self.panel.write_text("[ScrollMode]\nEnableScroll=False\n")
        self.profile.write_text("user change")
        self.make("1.10.0")
        self.install()
        self.assertEqual(self.profile.read_text(), "user change")
        self.assertIn("EnableScroll=False", self.panel.read_text())
        self.assertEqual((self.prefix / mac.DICT).read_bytes(), b"HLD11.10.0")
        with patch.object(mac, "replace") as write:
            self.install()
            write.assert_not_called()
        self.install(force=True)
        self.assertIn("EnableScroll=True", self.panel.read_text())
        self.make("1.9.0")
        with self.assertRaisesRegex(ValueError, "降级"):
            self.install()

    def test_preserve_existing_config(self):
        self.panel.parent.mkdir(parents=True)
        self.panel.write_text("[ScrollMode]\n# keep\nAutoExpand=False\n[Other]\nFoo=1\n")
        self.profile.write_text("[Groups/0]\nDefaultIM=rime\n[Groups/0/Items/0]\nName=rime\n")
        self.install()
        panel = self.panel.read_text()
        self.assertIn("# keep\nAutoExpand=False\nEnableScroll=True\n[Other]\nFoo=1", panel)
        self.assertEqual(mac.configure(panel), panel)
        profile = self.profile.read_text()
        self.assertIn("DefaultIM=rime", profile)
        self.assertIn("[Groups/0/Items/1]\nName=hlime", profile)
        self.assertEqual(mac.add_method(profile), profile)

    def test_rollback_and_plugin_only(self):
        self.install(plugin_only=True)
        self.assertFalse(self.config.exists())
        self.make("2.0.0")
        original = mac.replace

        def fail(path, blob):
            if path == self.prefix / mac.META:
                raise OSError("write error")
            original(path, blob)

        with patch.object(mac, "replace", fail), self.assertRaises(OSError):
            self.install()
        self.assertEqual((self.prefix / mac.DICT).read_bytes(), b"HLD11.0.0")
        self.assertTrue((self.prefix / mac.MODULE).read_bytes().endswith(b"1.0.0"))

    def test_reject_mixed_releases_and_bad_hash(self):
        self.make("2.0.0", "x86_64")
        with self.assertRaisesRegex(ValueError, "版本不一致"):
            mac.load_packages(self.out, "arm64")
        (self.out / "hlime-any.tar.bz2").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            mac.load_packages(self.out, "x86_64")

    def test_reject_unexpected_member_or_link(self):
        archive = self.out / "hlime-arm64.tar.bz2"
        for item in [tarfile.TarInfo("../escape"), tarfile.TarInfo(mac.MODULE)]:
            if item.name == mac.MODULE:
                item.type = tarfile.SYMTYPE
                item.linkname = "../escape"
            with tarfile.open(archive, "w:bz2") as tar:
                tar.addfile(item, io.BytesIO())
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            (self.out / (archive.name + ".sha256")).write_text(f"{digest}  {archive.name}")
            with self.assertRaisesRegex(ValueError, "异常文件"):
                mac.load_packages(self.out, "arm64")

    def test_local_cli_and_host_bootstrap(self):
        from contextlib import ExitStack
        from types import SimpleNamespace

        host = self.root / "Input Methods/Fcitx5.app/Contents"
        commands = []

        def run(argv, **kwargs):
            commands.append(argv[0])
            if argv[0] == "/usr/bin/open":
                for file in ["MacOS/Fcitx5", "lib/libFcitx5Core.7.dylib"]:
                    (host / file).parent.mkdir(parents=True, exist_ok=True)
                    (host / file).touch()
            return SimpleNamespace(stdout="0")

        argv = ["install_macos.py", "--from-dir", str(self.out)]
        with ExitStack() as stack:
            for obj, key, value in [
                (mac.sys, "platform", "darwin"), (mac.sys, "argv", argv),
                (mac.platform, "machine", lambda: "arm64"),
                (mac.platform, "mac_ver", lambda: ("13.3",)),
                (mac.os, "getuid", lambda: 501), (mac, "HOST", host),
                (mac.subprocess, "run", run), (mac.Path, "home", lambda: self.root),
            ]:
                stack.enter_context(patch.object(obj, key, value))
            stack.enter_context(patch.dict(mac.os.environ, {"FCITX_CONFIG_HOME": str(self.config)}))
            download = stack.enter_context(patch.object(mac, "download"))
            with patch.object(mac.sys, "argv", argv + ["--check"]):
                mac.main()
            download.assert_not_called()
            self.assertFalse(self.prefix.exists())
            mac.main()
            mac.main()
            download.assert_called_once()
            self.assertEqual(commands.count("/usr/bin/open"), 1)
            self.assertEqual(commands.count("/usr/bin/codesign"), 3)
            self.assertTrue((self.prefix / mac.MODULE).exists())
