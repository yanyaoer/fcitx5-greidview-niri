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
        with patch.object(checker, "api_releases", side_effect=checker.HTTPError("",403,"",{},None)), patch.object(checker,"urlopen") as read:
            read.return_value.__enter__.return_value.read.return_value = b'[{"assets":[]}]'
            self.assertEqual(checker.releases(), [{"assets":[]}])
            self.assertTrue(read.call_args.args[0].endswith("/installer/release-index.json"))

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
                patch.object(checker,"releases") as remote, \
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
