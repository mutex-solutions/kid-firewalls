"""Exercise packaging with synthetic in-memory files, not the working tree."""
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release


class ReleaseTests(unittest.TestCase):
    head = 'a' * 40

    def package(self):
        source = dict.fromkeys(['README.md', 'preview.py', 'apps/web/index.html', 'apps/web/hub.js',
                                'apps/web/compare.js', 'backend/console.py', 'qa/release.py'], b'example')
        with patch.object(release, 'source_files', return_value=source):
            return release.pack(None, self.head)

    def test_stable_archive_and_provenance(self):
        data = self.package()
        self.assertEqual(data, self.package())
        self.assertEqual(release.verify(data, self.head)['files'], 9)
        with self.assertRaises(ValueError):
            release.verify(data, 'b' * 40)

    def test_manifest_detects_modified_file(self):
        changed = io.BytesIO()
        with ZipFile(io.BytesIO(self.package())) as z, ZipFile(changed, 'w') as out:
            for name in z.namelist():
                out.writestr(z.getinfo(name), b'changed' if name.endswith('README.md') else z.read(name))
        with self.assertRaisesRegex(ValueError, 'manifest mismatch'):
            release.verify(changed.getvalue(), self.head)

    def test_runtime_and_private_inputs_rejected(self):
        for name in ['.git/config', 'private-state/info.md', 'state.sqlite', 'client.key',
                     'backend/__pycache__/main.pyc', '../other.md', 'artifacts/other.apk']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                release.validate(name, b'example')
        with self.assertRaises(ValueError):
            release.validate('evidence/body.json', b'{"code":"synthetic"}')

    def test_png_icons_are_limited_to_app_icon_assets(self):
        valid = b'\x89PNG\r\n\x1a\n' + b'example'
        release.validate('apps/ios/Assets.xcassets/AppIcon.appiconset/icon-1024.png', valid)
        release.validate('docs/images/console-schedule.png', valid)
        for name, raw in [('apps/ios/icon.png', valid), ('docs/other.png', valid),
                          ('apps/ios/Assets.xcassets/AppIcon.appiconset/icon-1024.png', b'not-a-png')]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                release.validate(name, raw)
