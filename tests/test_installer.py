import contextlib
import hashlib
import io
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from unittest.mock import patch

code = (Path(__file__).resolve().parents[1]/'install.sh').read_text()
installer = types.ModuleType('installer')
exec(code.split("<<'PYTHON'\n")[1].split("\nPYTHON\n")[0], installer.__dict__)


def release(*names, draft=False, preview=False):
    return dict(draft=draft, prerelease=preview, assets=[
        dict(name=n, state='uploaded', digest="sha256:"+hashlib.sha256(b'x').hexdigest(),
             size=1, id=i+1) for i,n in enumerate(names)])


class Installer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(installer,'BASE', self.base))
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.releases = [
            release('fcitx5-algo-hl-1.0.10-1.fc43.x86_64.rpm',
                    'fcitx5-algo-new-1.1.0-1.fc43.x86_64.rpm'),
            release('fcitx5-grid-1.0.0-1.fc43.x86_64.rpm', 'fcitx5-algo-hl-1.0.2-1.fc43.x86_64.rpm',
                    'fcitx5-grid_1.0.0-1ubuntu24.04_amd64.deb', 'fcitx5-algo-hl_1.0.0-1ubuntu24.04_amd64.deb'),
            release('fcitx5-grid-1.9.0-1.fc43.x86_64.rpm',draft=True),
            release('fcitx5-grid-1.9.1-1.fc43.x86_64.rpm',preview=True),
        ]

    def test_upgrade_only_changed_installed_packages(self):
        assets = installer.latest('fedora43',self.releases)
        with patch.object(installer,'installed',side_effect=lambda _,name: {
                'fcitx5-grid':'1.0.0-1','fcitx5-algo-hl':'1.0.2-1'}[name]):
            self.assertEqual([(k,v) for k,v,_ in installer.plan('fedora43',assets)],
                             [('fcitx5-algo-hl','1.0.10-1')])
        (self.base/'fcitx5-algo-new.version').touch()
        with patch.object(installer,'installed',side_effect=lambda _,name: '1.0.0-1' if name.endswith('-new') else '2.0.0-1'):
            self.assertEqual([k for k,_,_ in installer.plan('fedora43',assets)],['fcitx5-algo-new'])

    def test_first_install_and_no_downgrade(self):
        assets = installer.latest('ubuntu24.04',self.releases)
        with patch.object(installer,'installed',return_value=None):
            self.assertEqual([k for k,_,_ in installer.plan('ubuntu24.04',assets)],list(installer.PACKAGES))
            with self.assertRaises(RuntimeError):
                installer.plan('ubuntu24.04',{})
        with patch.object(installer,'installed',return_value='2.1.0-2'):
            self.assertFalse(installer.plan('ubuntu24.04',assets))

    def test_corruption_aborts_before_install(self):
        def write_wrong(cmd, **kw):
            self.assertEqual(cmd[0],'curl')
            cmd[cmd.index('-o')+1].write_bytes(b'y')
        assets=installer.latest('ubuntu24.04',self.releases)
        with patch.object(subprocess,'run',side_effect=write_wrong):
            with self.assertRaisesRegex(RuntimeError,'校验失败'):
                installer.install('ubuntu24.04',[('fcitx5-grid', *assets['fcitx5-grid'])])

    def test_unsupported_platform(self):
        with patch.object(installer.platform,'machine',return_value='aarch64'):
            with self.assertRaises(RuntimeError):
                installer.detect()

    def test_newer_releases_can_use_previous_builds(self):
        for family, numbers in [('fedora', ['43', '44', '45']),
                                ('ubuntu', ['24.04', '24.10', '25.10', '26.04', '26.10'])]:
            for number in numbers:
                with self.subTest(family=family, number=number), \
                        patch.object(installer.platform,'freedesktop_os_release',
                                     return_value={'ID':family, 'VERSION_ID':number}), \
                        patch.object(installer.platform,'machine',return_value='x86_64'):
                    system = installer.detect()
                    self.assertEqual(set(installer.latest(system,self.releases)),set(installer.PACKAGES) |
                                     ({'fcitx5-algo-new'} if family == 'fedora' else set()))
        for family, number in [('ubuntu','22.04'), ('fedora','42'), ('debian','13'), ('fedora','rawhide')]:
            with patch.object(installer.platform,'freedesktop_os_release',
                              return_value={'ID':family, 'VERSION_ID':number}), self.assertRaises(RuntimeError):
                installer.detect()

    def test_exact_target_and_never_newer_target(self):
        variants = [release('fcitx5-grid-1.0.0-1.fc44.x86_64.rpm',
                            'fcitx5-grid-9.0.0-1.fc45.x86_64.rpm',
                            'fcitx5-grid_1.0.0-1ubuntu26.04_amd64.deb',
                            'fcitx5-grid_9.0.0-1ubuntu26.10_amd64.deb')]
        for system, target in [('fedora44','.fc44.'), ('fedora43','.fc43.'),
                               ('ubuntu26.04','ubuntu26.04_'), ('ubuntu25.10','ubuntu24.04_')]:
            item=installer.latest(system,self.releases+variants)['fcitx5-grid']
            self.assertIn(target,item[1]['name'])

    def test_check_only(self):
        with patch.object(installer.sys,'argv',['installer','--check']), \
                patch.object(installer,'detect',return_value='fedora43'), \
                patch.object(installer,'installed',return_value=None), \
                patch.object(installer,'releases',return_value=self.releases), \
                patch.object(installer,'activate') as activate, patch.object(installer,'install') as install:
            installer.main()
            activate.assert_not_called()
            install.assert_not_called()
