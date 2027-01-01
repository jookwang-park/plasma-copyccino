"""Local, non-overwriting copies for the Copyccino Dolphin actions."""

import os
import stat
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from gitignore import GitIgnore


@dataclass(frozen=True)
class Exclusions:
    folders: frozenset[str] = frozenset({".git", "target", "targets", "node_modules"})
    files: frozenset[str] = frozenset()
    gitignore: bool = False
    keep_lists: bool = False  # Apply the lists in addition to a .gitignore.

    @classmethod
    def parse(cls, folders: str, files: str, gitignore: bool = False, keep_lists: bool = False):
        def names(text, directory):
            for line in text.split("\n"):
                if not line:
                    continue
                name = line.removesuffix("/") if directory else line
                if name in ("", ".", "..") or "/" in name or "\0" in name:
                    raise ValueError(f"Enter a single file or folder name without a path.\n{line}")
                yield name

        return cls(
            frozenset(names(folders, True)), frozenset(names(files, False)), gitignore, keep_lists
        )

    def excludes(self, name: str, mode: int, scope: GitIgnore = GitIgnore()) -> bool:
        directory = stat.S_ISDIR(mode)
        listed = name in (self.folders if directory else self.files)
        # A .gitignore never mentions .git itself, so the lists always decide that.
        if not scope or name == ".git":
            return listed
        return (self.keep_lists and listed) or scope.ignores(name, directory)


def _available_path(path: Path, directory: bool) -> Path:
    suffix = "" if directory else path.suffix
    base = path.name.removesuffix(suffix)
    candidate = path
    number = 1
    while os.path.lexists(candidate):
        candidate = path.with_name(f"{base} ({number}){suffix}")
        number += 1
    return candidate


def _copy_file(source: Path, dest: Path, report: Callable[[Path], None]):
    # Keep the new file private until its contents and permissions are ready.
    with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW), "rb") as reader:
        fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(fd, "wb") as writer:
                while block := reader.read(1024 * 1024):
                    report(source)
                    writer.write(block)
        except Exception:
            dest.unlink(missing_ok=True)
            raise


def copy_items(
    sources: Iterable[Path],
    destination: Path,
    exclusions: Exclusions,
    report: Callable[[Path], None] = lambda path: None,
) -> list[Path]:
    """Copy each selected item into destination, pruning excluded directories."""
    destination = destination.resolve(strict=True)
    if not destination.is_dir():
        raise NotADirectoryError(str(destination))

    # Validate all roots before creating any output, including symlinked destinations.
    roots = []
    for source in sources:
        info = source.lstat()
        scope = GitIgnore.inside(source.parent) if exclusions.gitignore else GitIgnore()
        if exclusions.excludes(source.name, info.st_mode, scope):
            continue
        if not source.name or source.name == ".." or (
            stat.S_ISDIR(info.st_mode) and destination.is_relative_to(source.resolve(strict=True))
        ):
            raise ValueError(f"Choose a destination outside the source folder.\n{source}")
        roots.append((source, info, scope))

    def copy_entry(src: Path, dest: Path, info: os.stat_result, scope: GitIgnore):
        report(src)
        if stat.S_ISLNK(info.st_mode):
            dest.symlink_to(os.readlink(src))
            return
        if stat.S_ISDIR(info.st_mode):
            dest.mkdir(mode=0o700)
            if exclusions.gitignore:
                scope = scope.enter(src)
            with os.scandir(src) as children:
                for child in children:
                    child_info = child.stat(follow_symlinks=False)
                    if not exclusions.excludes(child.name, child_info.st_mode, scope):
                        copy_entry(Path(child.path), dest / child.name, child_info, scope)
        elif stat.S_ISREG(info.st_mode):
            _copy_file(src, dest, report)
        else:
            raise ValueError(f"Only files, folders and symbolic links can be copied.\n{src}")
        dest.chmod(info.st_mode & 0o777)
        os.utime(dest, ns=(info.st_atime_ns, info.st_mtime_ns))

    copied = []
    for source, info, scope in roots:
        dest = _available_path(destination / source.name, stat.S_ISDIR(info.st_mode))
        copy_entry(source, dest, info, scope)
        copied.append(dest)
    return copied
