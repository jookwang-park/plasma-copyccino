# Copyccino

Copy a project folder in KDE Dolphin and leave out `node_modules`, `.git` and build artifacts. Copyccino adds **Paste with Exclusions** to the right-click menu on Plasma 6. Save your exclusion list once and reuse it across projects.

## Install

[Download copyccino.pyz](https://github.com/jookwang-park/plasma-copyccino/releases/download/v0.0.1/copyccino.pyz). Open a terminal in the download folder and run one command.

```sh
python3 copyccino.pyz
```

Right-click a local folder in Dolphin and look for **Copyccino**. If the menu is missing, close and reopen Dolphin.

You need Linux, Dolphin for Plasma 6 and Python 3.10 or newer. The installer runs under your account without `sudo`. It uses your existing PySide6 installation when available. Otherwise it uses Python’s `venv` module to install PySide6 Essentials in a private environment. This step needs an internet connection.

**Installing from GitHub source?** Choose **Code → Download ZIP**, extract the archive and run `python3 install.py` in the extracted folder.

## Paste a project

1. Select one or more files or folders in Dolphin and press **Ctrl+C**.
2. Right-click the destination folder or empty space inside it.
3. Choose **Copyccino → Paste with Exclusions**.

Use **Ctrl+V** for a regular paste. If your version of Dolphin lists **Paste with Exclusions** in **Configure Keyboard Shortcuts**, you can assign it a shortcut and use it with a destination folder selected.

## Choose what to skip

Open **Copyccino → Configure Exclusions…** from a folder’s right-click menu. Enter one name per line and click **Save**.

The default folder list contains `.git`, `node_modules`, `target` and `targets`. The file list starts empty. The screenshot shows two optional file exclusions.

- Names in the lists match exactly, including case, at every level. Paths and wildcard patterns are unsupported there.
- Adding `target` or `target/` under **Folder names** skips both `app/target/` and `app/backend/target/`. A file named `target` stays in the copy.
- Adding `.env` under **File names** skips `.env` but keeps `.env.example`.

### Use a project's .gitignore

Turn on **Use a project's .gitignore** in the same window and choose how it works with your lists. It is off by default.

- **Replace lists** follows only the `.gitignore` in projects that have one.
- **In addition to lists** skips everything that matches the `.gitignore` or your lists. A `!` exception in a `.gitignore` does not bring back a name from your lists.

With either choice:

- Folders without a `.gitignore` use your lists.
- `.gitignore` files never mention `.git`, so a `.git` folder is skipped only if it is in your folder list, as it is by default.
- Patterns work as they do in Git, including `!` exceptions and `.gitignore` files in subfolders. Git does not need to be installed.
- When you copy part of a Git repository, the `.gitignore` files in its parent folders apply too, up to the top of the repository.
- Files that match a pattern are skipped even if they were committed to Git. Copyccino does not read `.git/info/exclude` or your global Git ignore file.

## Copy behavior

- Copyccino accepts local files and folders copied with **Ctrl+C**. It rejects cut items, remote URLs and destinations inside the source folder.
- Existing items stay intact. A second copy of `app` becomes `app (1)`.
- Symbolic links are copied as links and are matched as files, not folders.
- Canceling removes the file currently being written. Completed items remain. Dolphin’s **Undo** history does not include Copyccino operations.

## Update or remove

Run the latest installer again to update. To remove Copyccino, run the following command from the download folder.

```sh
python3 copyccino.pyz --uninstall
```

You can also run `python3 install.py --uninstall` from the source folder. Both methods keep your settings in `~/.config/copyccino/exclusions.ini`. The installer and settings respect `XDG_DATA_HOME` and `XDG_CONFIG_HOME`.

## Development

With PySide6 installed, run the tests and build the release file from the project root.

```sh
python3 -m unittest
python3 install.py --build dist/copyccino.pyz
```
