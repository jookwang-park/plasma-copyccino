"""Dolphin service menu entry points."""

import sys
from concurrent.futures import CancelledError
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QEvent, QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
    QMessageBox, QPlainTextEdit, QProgressBar, QRadioButton, QVBoxLayout,
)

from copying import Exclusions, copy_items


def settings():
    return QSettings(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, "copyccino", "exclusions"
    )


def read_settings():
    config = settings()
    folders = config.value("folders", "\n".join(sorted(Exclusions().folders)), type=str)
    files = config.value("files", "", type=str)
    gitignore = config.value("gitignore", False, type=bool)
    keep_lists = config.value("gitignoreKeepsLists", False, type=bool)
    if config.status() != QSettings.Status.NoError:
        raise OSError(f"Could not read your exclusions.\n{config.fileName()}")
    return folders, files, gitignore, keep_lists


def show_error(parent, message):
    box = QMessageBox(QMessageBox.Icon.Warning, "Copyccino", "", parent=parent)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(str(message))
    box.exec()


class SettingsDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Configure Exclusions")
        self.resize(540, 320)
        layout = QVBoxLayout(self)
        heading = QLabel("Copyccino")
        font = heading.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.2)
        heading.setFont(font)
        layout.addWidget(heading)
        description = QLabel(
            "Paste with Exclusions skips matching items at every level.\n"
            "Enter one name per line. Names are case-sensitive."
        )
        description.setWordWrap(True)
        layout.addWidget(description)
        layout.addSpacing(6)
        columns = QHBoxLayout()
        layout.addLayout(columns)
        folders, files, gitignore, keep_lists = read_settings()
        self.folders = QPlainTextEdit(folders)
        self.files = QPlainTextEdit(files)
        for title, editor, example in [
            ("&Folder names", self.folders, "e.g. node_modules"),
            ("F&ile names", self.files, "e.g. .DS_Store"),
        ]:
            column = QVBoxLayout()
            label = QLabel(title)
            label.setBuddy(editor)
            column.addWidget(label)
            editor.setPlaceholderText(example)
            editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            editor.setTabChangesFocus(True)
            column.addWidget(editor)
            columns.addLayout(column)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.gitignore = QCheckBox("Use a &project's .gitignore:")
        self.replace_lists = QRadioButton("&Replace lists")
        self.replace_lists.setToolTip("A .git folder is still skipped when it is in your folder list.")
        self.keep_lists = QRadioButton("In &addition to lists")
        for button in (self.gitignore, self.replace_lists, self.keep_lists):
            row.addWidget(button)
        row.addStretch()
        for choice in (self.replace_lists, self.keep_lists):
            choice.setEnabled(gitignore)
            self.gitignore.toggled.connect(choice.setEnabled)
        self.gitignore.setChecked(gitignore)
        (self.keep_lists if keep_lists else self.replace_lists).setChecked(True)
        buttons = QDialogButtonBox()
        buttons.addButton("Save", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept(self):
        folders = self.folders.toPlainText()
        files = self.files.toPlainText()
        try:
            Exclusions.parse(folders, files)
        except ValueError as error:
            show_error(self, error)
            return
        config = settings()
        config.setValue("folders", folders)
        config.setValue("files", files)
        config.setValue("gitignore", self.gitignore.isChecked())
        config.setValue("gitignoreKeepsLists", self.keep_lists.isChecked())
        config.sync()
        if config.status() != QSettings.Status.NoError:
            show_error(self, f"Could not save your exclusions.\n{config.fileName()}")
            return
        super().accept()


def clipboard_paths(mime):
    urls = mime.urls() if mime is not None else []
    if not urls:
        raise ValueError("Copy a file or folder in Dolphin first.")
    if bytes(mime.data("application/x-kde-cutselection")) == b"1":
        raise ValueError("These items were cut. Copy them with Ctrl+C to use exclusions.")
    paths = []
    for url in urls:
        path = Path(url.toLocalFile())
        if not url.isLocalFile() or url.host() or not path.is_absolute():
            raise ValueError("Copyccino can only paste local files and folders.")
        paths.append(path)
    return paths


class CopyWorker(QThread):
    progress = Signal(str)

    def __init__(self, sources, destination, exclusions):
        super().__init__()
        self.sources = sources
        self.destination = destination
        self.exclusions = exclusions
        self.error = None
        self.last_update = 0

    def report(self, source):
        if self.isInterruptionRequested():
            raise CancelledError
        now = monotonic()
        if now - self.last_update > 0.1:
            self.last_update = now
            self.progress.emit(source.name)

    def run(self):
        try:
            copied = copy_items(self.sources, self.destination, self.exclusions, self.report)
            if not copied:
                self.error = "Your exclusions match every item on the clipboard."
        except CancelledError:
            pass
        except Exception as error:
            self.error = str(error)


class PasteDialog(QDialog):
    def __init__(self, destination):
        super().__init__()
        self.destination = destination
        self.worker = None
        self.started = False
        self.setWindowTitle("Paste with Exclusions")
        self.setFixedWidth(420)
        layout = QVBoxLayout(self)
        self.label = QLabel("Reading the clipboard…")
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.label)
        bar = QProgressBar()
        bar.setRange(0, 0)
        layout.addWidget(bar)
        self.buttons = QDialogButtonBox()
        self.buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def event(self, event):
        # Wayland offers clipboard contents to the focused client.
        if event.type() == QEvent.Type.WindowActivate and not self.started:
            self.started = True
            QTimer.singleShot(0, self.start_copy)
        return super().event(event)

    def start_copy(self):
        try:
            sources = clipboard_paths(QApplication.clipboard().mimeData())
            exclusions = Exclusions.parse(*read_settings())
        except (OSError, ValueError) as error:
            show_error(self, error)
            self.reject()
            return
        self.worker = CopyWorker(sources, self.destination, exclusions)
        self.worker.progress.connect(self.update_label)
        self.worker.finished.connect(self.finish_copy)
        self.worker.start()

    def update_label(self, name):
        self.label.setText(self.fontMetrics().elidedText(
            f"Copying {name}", Qt.TextElideMode.ElideMiddle, self.label.width()
        ))

    def finish_copy(self):
        self.worker.wait()
        if self.worker.error:
            show_error(self, self.worker.error)
        self.accept()

    def reject(self):
        if self.worker and self.worker.isRunning():
            self.worker.requestInterruption()
            self.buttons.setEnabled(False)
            self.label.setText("Canceling…")
        else:
            super().reject()


def main():
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Copyccino")
    app.setWindowIcon(QIcon.fromTheme("edit-paste"))
    try:
        if sys.argv[1:2] == ["settings"]:
            dialog = SettingsDialog()
        elif len(sys.argv) == 3 and sys.argv[1] == "paste":
            dialog = PasteDialog(Path(sys.argv[2]))
        else:
            sys.exit("Usage: copyccino.py settings | paste DIRECTORY")
        dialog.exec()
    except OSError as error:
        show_error(None, error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
