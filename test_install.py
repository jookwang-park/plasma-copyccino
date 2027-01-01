import os
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory


class InstallTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir="/var/tmp")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / "user data"
        self.config = self.root / "config/copyccino/exclusions.ini"
        self.menu = self.data / "kio/servicemenus/copyccino.desktop"
        self.app = self.data / "copyccino"
        self.source = Path(__file__).with_name("install.py").resolve()

    def run_installer(self, script, *args):
        env = dict(os.environ, XDG_DATA_HOME=str(self.data),
                   XDG_CONFIG_HOME=str(self.root / "config"), PIP_NO_INDEX="1")
        subprocess.run([sys.executable, script, *args], cwd=self.root, env=env,
                       check=True, stdout=subprocess.PIPE)

    def test_download_install_update_and_uninstall(self):
        download = self.root / "download/copyccino.pyz"
        self.run_installer(self.source, "--build", download)
        with zipfile.ZipFile(download) as archive:
            self.assertEqual(set(archive.namelist()), {
                "__main__.py", "copyccino.py", "copying.py", "gitignore.py", "copyccino.desktop.in"
            })
        self.run_installer(download)
        self.assertTrue(os.access(self.menu, os.X_OK))
        installed = self.app / "copyccino.pyz"
        desktop = self.menu.read_text(encoding="utf-8")
        self.assertIn(f'"{installed}" paste %f', desktop)
        self.assertIn(f'"{installed}" settings %f', desktop)
        self.assertIn("Name=Paste with Exclusions", desktop)
        self.assertIn("Name=Configure Exclusions…", desktop)
        self.assertFalse((self.app / "venv").exists())
        self.config.parent.mkdir(parents=True)
        self.config.write_text("[General]\nfolders=build\n")
        self.run_installer(self.source)
        self.assertEqual(installed.read_bytes(), download.read_bytes())
        self.run_installer(download, "--uninstall")
        self.assertFalse(self.menu.exists())
        self.assertFalse(self.app.exists())
        self.assertEqual(self.config.read_text(), "[General]\nfolders=build\n")

    def test_uninstall_leaves_unrelated_files_alone(self):
        env = self.app / "venv"
        env.mkdir(parents=True)
        (env / "pyvenv.cfg").touch()
        self.run_installer(self.source, "--uninstall")
        self.assertTrue((env / "pyvenv.cfg").exists())
