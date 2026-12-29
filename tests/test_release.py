"""Keep server sources in GitHub releases and generated data out of them."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools import github_release as release


class ReleaseTests(unittest.TestCase):
    def test_client_server_and_tests_are_reproducible_from_source(self):
        with TemporaryDirectory() as folder:
            target = Path(folder) / 'Hades-GitHub.zip'
            with patch.object(release, 'OUT', target), redirect_stdout(StringIO()):
                release.package()
            with ZipFile(target) as source:
                names = source.namelist()
                self.assertEqual(len(names), len(set(names)))
                for name in ('Start Hades.cmd', 'requirements.txt', 'docs/SERVER.md',
                             'public/index.html', 'web/app.js', 'web/portraits.js',
                             'tools/github_release.py', 'data/profiles.json', 'docs/WORKFLOW.md',
                             'Start CDN.cmd', 'Start Server.cmd', 'tools/windows_release.py'):
                    self.assertIn(name, names)
                for pattern in ('*.py', 'tests/*.py', 'web/*.js', 'web/*.css', 'tools/*.py', 'docs/*.md',
                                'Local/*', 'Server/*', 'Netlify/*'):
                    for path in release.ROOT.glob(pattern):
                        self.assertIn(path.relative_to(release.ROOT).as_posix(), names)
                self.assertIn(b'window.HADES_CDN = null', source.read('public/config.js'))
                self.assertNotIn('data/story_assets.json', names)
                self.assertNotIn('public/app.js', names)
                for name in names:
                    if name.endswith('.md'):
                        self.assertNotRegex(source.read(name).decode('utf8'), r'[А-Яа-яЁё]')
                    self.assertNotIn(name.split('/')[0], ('.cache', '.venv', 'node_modules', 'movies', 'dist'))
                    self.assertFalse(name.startswith(('docs/reports/', 'Alpha Persei ', '.env')))
                    self.assertNotIn(Path(name).suffix.lower(), ('.ys', '.bytes', '.mp4', '.usm', '.acb',
                                                               '.db', '.webp', '.png', '.jsonl'))
                    self.assertEqual(source.read(name), (release.ROOT / name).read_bytes())
