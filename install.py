"""Build, install or remove the Copyccino Dolphin service menu."""

import argparse
import os
import shutil
import subprocess
import sys
import zipfile
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile


SOURCE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
APP = DATA / "copyccino"
ARCHIVE = APP / "copyccino.pyz"
MENU = DATA / "kio/servicemenus/copyccino.desktop"
ENV = APP / "venv"
ENV_MARKER = ENV / ".copyccino"


def exec_argument(path):
    # The desktop entry reader unescapes the string before Exec tokenization.
    value = str(path).replace("%", "%%")
    for char in ('\\', '"', '$', '`'):
        value = value.replace(char, '\\' + char)
    return '"' + value.replace('\\', '\\\\') + '"'


def build():
    """The installer doubles as the archive entry point."""
    if SOURCE.is_file():
        return SOURCE.read_bytes()

    content = BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        for name in (
            "install.py", "copyccino.py", "copying.py", "gitignore.py", "copyccino.desktop.in"
        ):
            entry = "__main__.py" if name == "install.py" else name
            archive.writestr(
                zipfile.ZipInfo(entry), (SOURCE / name).read_bytes(),
                compress_type=zipfile.ZIP_DEFLATED,
            )
    return content.getvalue()


def write_file(path, content, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        try:
            temp.write(content)
            temp.close()
            os.chmod(temp.name, mode)
            os.replace(temp.name, path)
        finally:
            Path(temp.name).unlink(missing_ok=True)


def has_qt(python):
    return python.is_file() and subprocess.run(
        [python, "-B", "-c", "import PySide6.QtWidgets"],
        cwd=APP, stderr=subprocess.DEVNULL,
    ).returncode == 0


def choose_python():
    python = Path(sys.executable)
    if has_qt(python):
        return python
    if ENV.is_symlink() or (ENV.exists() and not ENV_MARKER.is_file()):
        sys.exit(f"Cannot create a virtual environment in {ENV}. The path is already in use.")
    private = ENV / "bin/python"
    if has_qt(private):
        return private

    print("Installing PySide6 Essentials in Copyccino's private environment…", flush=True)
    ENV.mkdir(exist_ok=True)
    ENV_MARKER.touch()
    try:
        subprocess.run([python, "-m", "venv", ENV], check=True)
        subprocess.run(
            [private, "-m", "pip", "install", "--disable-pip-version-check",
             "--only-binary=:all:", "PySide6-Essentials>=6.5,<7"],
            check=True,
        )
    except subprocess.CalledProcessError:
        sys.exit("Setup failed. Install PySide6 or Python's venv package for your "
                 "distribution, then run the installer again.")
    if not has_qt(private):
        sys.exit("Could not load Qt Widgets. Install your distribution's PySide6 package and retry.")
    return private


def install():
    if sys.version_info < (3, 10):
        sys.exit("Copyccino requires Python 3.10 or newer.")
    APP.mkdir(parents=True, exist_ok=True)
    python = choose_python()
    write_file(ARCHIVE, build(), 0o644)
    with zipfile.ZipFile(ARCHIVE) as archive:
        menu = archive.read("copyccino.desktop.in").decode("utf-8")
    command = f"{exec_argument(python)} -B {exec_argument(ARCHIVE)}"
    write_file(MENU, menu.replace("@COMMAND@", command).encode("utf-8"), 0o755)
    print("Copyccino installed. Right-click a local folder in Dolphin and select Copyccino.")


def uninstall():
    MENU.unlink(missing_ok=True)
    ARCHIVE.unlink(missing_ok=True)
    if not ENV.is_symlink() and ENV_MARKER.is_file():
        shutil.rmtree(ENV)
    if APP.is_dir() and not any(APP.iterdir()):
        APP.rmdir()
    print("Copyccino removed. Your saved exclusions are unchanged.")


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("settings", "paste"):
        from copyccino import main as run_dialog
        return run_dialog()

    parser = argparse.ArgumentParser(description="Install Copyccino for the current user.")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--uninstall", action="store_true", help="remove Copyccino and keep settings")
    options.add_argument("--build", type=Path, metavar="FILE", help="build a portable .pyz installer")
    args = parser.parse_args()
    if args.build:
        write_file(args.build, build(), 0o644)
        print(args.build)
    elif args.uninstall:
        uninstall()
    else:
        install()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except OSError as error:
        sys.exit(f"Copyccino could not complete the operation. {error}")
