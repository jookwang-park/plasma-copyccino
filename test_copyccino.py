import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QMimeData, QSettings, QTimer, QUrl
from PySide6.QtWidgets import QApplication, QDialog

from copyccino import PasteDialog, SettingsDialog, clipboard_paths, read_settings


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
        self.assertEqual(read_settings(), (".git\nCafé cache/\nnode_modules", ".env", False, False))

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
        self.assertEqual(read_settings(), ("", "", False, False))
        edited = SettingsDialog()
        edited.files.setPlainText("file")
        edited.reject()
        self.assertEqual(read_settings(), ("", "", False, False))

    def test_gitignore_option_is_saved_and_used_by_paste(self):
        source = self.root / "project"
        (source / "target").mkdir(parents=True)
        (source / "debug.log").touch()
        (source / ".gitignore").write_text("*.log\n")
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(source))])
        self.app.clipboard().setMimeData(mime)
        for name, enabled, keep_lists, expected in [
            ("replace", True, False, {".gitignore", "target"}),
            ("add", True, True, {".gitignore"}),
            ("off", False, True, {".gitignore", "debug.log"}),
        ]:
            settings = SettingsDialog()
            settings.gitignore.setChecked(enabled)
            (settings.keep_lists if keep_lists else settings.replace_lists).setChecked(True)
            settings.accept()
            reopened = SettingsDialog()
            self.assertEqual(reopened.gitignore.isChecked(), enabled)
            self.assertEqual(reopened.keep_lists.isChecked(), keep_lists)
            self.assertEqual(reopened.replace_lists.isChecked(), not keep_lists)
            self.assertEqual(reopened.keep_lists.isEnabled(), enabled)
            destination = self.root / name
            destination.mkdir()
            dialog = PasteDialog(destination)
            QTimer.singleShot(5000, dialog, dialog.reject)
            self.assertEqual(dialog.exec(), QDialog.DialogCode.Accepted)
            self.warning.assert_not_called()
            self.assertEqual({p.name for p in (destination / "project").iterdir()}, expected)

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
