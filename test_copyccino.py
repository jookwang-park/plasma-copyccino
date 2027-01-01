import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QMimeData, QSettings, QTimer, QUrl
from PySide6.QtWidgets import QApplication, QDialog

from copyccino import PasteDialog, SettingsDialog, clipboard_paths, read_lists


class DolphinActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication(["copyccino-test", "-platform", "offscreen"])

    def setUp(self):
        temp = TemporaryDirectory(dir="/var/tmp")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        config = str(self.root / "exclusions.ini")
        patches = ExitStack()
        self.addCleanup(patches.close)
        patches.enter_context(patch("copyccino.settings", side_effect=lambda: QSettings(
            config, QSettings.Format.IniFormat
        )))
        self.warning = patches.enter_context(patch("copyccino.show_error"))
        self.addCleanup(self.app.clipboard().clear)

    def test_saved_lists_are_reused_on_every_paste(self):
        settings = SettingsDialog()
        settings.folders.setPlainText(".git\nCafé cache/\nnode_modules")
        settings.files.setPlainText(".env")
        settings.accept()
        self.assertEqual(read_lists(), (".git\nCafé cache/\nnode_modules", ".env"))

        source = self.root / "A #1"
        (source / "sub/Café cache").mkdir(parents=True)
        (source / "sub/.env").touch()
        (source / "sub/target").mkdir()
        file = self.root / "Notes 🐬.txt"
        file.touch()
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(p)) for p in [source, file]])
        self.app.clipboard().setMimeData(mime)
        for name in ["first", "second"]:
            destination = self.root / name
            destination.mkdir()
            dialog = PasteDialog(destination)
            QTimer.singleShot(5000, dialog, dialog.reject)
            self.assertEqual(dialog.exec(), QDialog.DialogCode.Accepted)
            self.warning.assert_not_called()
            self.assertTrue((destination / file.name).is_file())
            sub = destination / source.name / "sub"
            self.assertEqual([p.name for p in sub.iterdir()], ["target"])

    def test_empty_lists_disable_defaults_and_cancel_preserves_saved_settings(self):
        settings = SettingsDialog()
        settings.folders.clear()
        settings.accept()
        self.assertEqual(read_lists(), ("", ""))
        edited = SettingsDialog()
        edited.files.setPlainText("file")
        edited.reject()
        self.assertEqual(read_lists(), ("", ""))

    def test_cut_remote_or_plain_text_is_not_copied(self):
        mime = QMimeData()
        mime.setText("/home/example")
        with self.assertRaises(ValueError):
            clipboard_paths(mime)
        mime.setUrls([QUrl.fromLocalFile("/home/example"), QUrl("smb://host/share")])
        with self.assertRaises(ValueError):
            clipboard_paths(mime)
        mime.setUrls([QUrl.fromLocalFile("/home/example")])
        mime.setData("application/x-kde-cutselection", b"1")
        with self.assertRaises(ValueError):
            clipboard_paths(mime)
