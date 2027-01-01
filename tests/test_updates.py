import importlib.machinery
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

loader = importlib.machinery.SourceFileLoader("checker", str(Path(__file__).resolve().parents[1]/"packaging/fcitx5-grid-check"))
checker = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(checker)


def release(*assets, **flags):
    return dict(assets=[dict(name=name, state="uploaded") for name in assets], **flags)


class Updates(unittest.TestCase):
    def test_limit_fallback(self):
        with patch.object(checker.catalog, "gh_request",return_value=None), patch.object(checker.catalog, "public_json", side_effect=[checker.catalog.HTTPError("",403,"",{},None),[{"assets":[]}]]) as read:
            self.assertEqual(checker.catalog.releases(), [{"assets":[]}])
            self.assertTrue(read.call_args.args[0].endswith("/installer/release-index.json"))

    def test_newer_builds_match_the_running_os(self):
        releases = [release("fcitx5-grid-1.1.0-1.fc43.x86_64.rpm",
                            "fcitx5-grid-1.2.0-1.fc45.x86_64.rpm",
                            "fcitx5-grid-1.3.0-1.fc46.x86_64.rpm",
                            "fcitx5-grid_1.1.0-1ubuntu24.04_amd64.deb",
                            "fcitx5-grid_1.2.0-1ubuntu26.04_amd64.deb",
                            "fcitx5-grid_1.3.0-1ubuntu26.10_amd64.deb")]
        for system in ("fedora45", "ubuntu26.04"):
            self.assertEqual(checker.available(releases, system), {"fcitx5-grid":"1.2.0-1"})

    def test_generated_installer_matches_shared_code(self):
        import subprocess
        import sys
        root = Path(__file__).resolve().parents[1]
        subprocess.run([sys.executable, root/"tools/render_installer.py", "--check"], check=True)
        subprocess.run(["bash", "-n", root/"install.sh"], check=True)

    def test_gh_and_public_fallback_have_identical_results(self):
        import json
        records = [release("fcitx5-algo-hl-1.1.0-1.fc43.x86_64.rpm")]
        with patch.object(checker.catalog, "gh_request", return_value=json.dumps(records)), patch.object(checker.catalog,"public_json") as public:
            self.assertEqual(checker.catalog.releases(quiet=True), records)
            public.assert_not_called()
        with patch.object(checker.catalog,"gh_request",return_value=None), patch.object(checker.catalog,"public_json",return_value=records):
            self.assertEqual(checker.catalog.releases(quiet=True), records)

    def test_new_engines_and_updates(self):
        releases = [
            release("fcitx5-algo-hl-1.0.2-1.fc43.x86_64.rpm",
                    "fcitx5-grid-1.0.0-1.fc43.x86_64.rpm",
                    "fcitx5-algo-hl_1.0.2-1ubuntu24.04_amd64.deb"),
            release("fcitx5-algo-hl-1.0.10-1.fc43.x86_64.rpm",
                    "fcitx5-algo-new-2.1.0-2.fc43.x86_64.rpm",
                    "fcitx5-algo-old-2.1.0-2.fc42.x86_64.rpm"),
            release("fcitx5-algo-hl-2.0.0-1.fc43.x86_64.rpm", draft=True),
            release("fcitx5-algo-hl-3.0.0-1.fc43.x86_64.rpm", prerelease=True),
        ]
        latest = checker.available(releases, "fedora43")
        self.assertEqual(checker.changes({"fcitx5-grid": "1.0.0-1", "fcitx5-algo-hl": "1.0.2-1"}, latest),
                         {"fcitx5-algo-hl": "1.0.10-1", "fcitx5-algo-new": "2.1.0-2"})
        self.assertEqual(checker.available(releases, "ubuntu24.04"), {"fcitx5-algo-hl": "1.0.2-1"})
        self.assertFalse(checker.changes({"fcitx5-grid": "1.1.1-1"}, {"fcitx5-grid": "1.1.0-9"}))

    def test_notification_and_network_failure(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(checker,"BASE",Path(tmp)), \
                patch.dict(checker.os.environ, XDG_STATE_HOME=tmp), \
                patch.object(checker.catalog,"releases") as remote, \
                patch.object(checker.catalog,"detect",return_value="ubuntu26.04"), \
                patch.object(checker.shutil,"which",return_value=True), \
                patch.object(checker.subprocess,"run") as notify:
            (Path(tmp)/"platform").write_text("ubuntu24.04")
            (Path(tmp)/"fcitx5-grid.version").write_text("1.0.0-1")
            remote.return_value = [release("fcitx5-algo-hl_1.0.0-1ubuntu24.04_amd64.deb")]
            checker.check(True)
            checker.check(True)
            notify.assert_called_once()
            state = Path(tmp)/"fcitx5-grid/notified.json"
            before = state.read_bytes()
            remote.side_effect = OSError("offline")
            with self.assertRaises(OSError):
                checker.check(True)
            self.assertEqual(before, state.read_bytes())
            remote.side_effect = None
            (Path(tmp)/"fcitx5-algo-hl.version").write_text("1.0.0-1")
            checker.check(True)
            self.assertEqual(state.read_text(), "{}")

if __name__ == "__main__":
    unittest.main()
