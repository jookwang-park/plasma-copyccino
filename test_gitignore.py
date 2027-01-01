import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from copying import Exclusions, copy_items
from gitignore import GitIgnore


class GitIgnoreTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir="/var/tmp")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "project"
        self.dest = self.root / "copy"
        self.source.mkdir()
        self.dest.mkdir()

    def create(self, *names, root=None):
        for name in names:
            path = (root or self.source) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.mkdir() if name.endswith("/") else path.touch()

    def paste(self, *sources, rules=Exclusions(gitignore=True)):
        """Return the copied files and the copied folders that are empty."""
        copy_items(sources or [self.source], self.dest, rules)
        return {
            path.relative_to(self.dest).as_posix() for path in self.dest.rglob("*")
            if path.is_symlink() or not path.is_dir() or not any(path.iterdir())
        }

    def assert_ignored(self, content, ignored, kept):
        """Names that end with a slash are folders."""
        (self.source / ".gitignore").write_bytes(content)
        for names, expected in [(ignored, True), (kept, False)]:
            for name in names:
                with self.subTest(content=content, name=name):
                    *parents, last = Path(name).parts
                    scope = GitIgnore().enter(self.source)
                    for parent in parents:
                        scope = scope.enter(self.source / parent)
                    self.assertEqual(scope.ignores(last, name.endswith("/")), expected)

    def test_patterns(self):
        for content, ignored, kept in [
            (b"build/", ["build/", "a/build/"], ["build"]),
            (b"/build", ["build", "build/"], ["a/build"]),
            (b"docs/*.txt", ["docs/a.txt"], ["a.txt", "docs/b/a.txt", "x/docs/a.txt"]),
            (b"*.py[cod]", ["a.pyc", "b/a.pyo"], ["a.py", "a.pyx"]),
            (b"**/logs", ["logs/", "a/b/logs"], ["xlogs"]),
            (b"a/**/z", ["a/z", "a/b/z", "a/b/c/z"], ["z", "a/bz"]),
            (b"a/**", ["a/b", "a/b/c"], ["a/"]),
            (b"*.log\n!keep.log", ["a.log"], ["keep.log"]),
            (b"!keep.log\n*.log", ["keep.log"], []),
            (b"# note\n\\#a\n\\!b\n\nc \nd\\ ", ["#a", "!b", "c", "d "], ["# note", "c ", "d"]),
            (b"\xef\xbb\xbfone\r\ntwo\r\n", ["one", "two"], ["two\r"]),
            (b"[!a-c]1\n[[:digit:]]z\n[]-]", ["d1", "7z", "]", "-"], ["a1", "az"]),
            (b"[a\n[z\nb\\\n[[:nope:]]", [], ["[a", "a", "b", "b\\", "n"]),
            (b"caf\xc3\xa9", ["café"], ["cafe"]),
            (b"/\n!\n//", [], ["a", "a/"]),
        ]:
            self.assert_ignored(content, ignored, kept)

    def test_gitignore_replaces_lists_only_where_one_applies(self):
        self.create("py/target/a", "py/.venv/b", "py/.env", "py/.git/HEAD",
                    "other/target/c", "other/.env", "other/.venv/d")
        (self.source / "py/.gitignore").write_text(".venv/\n")
        rules = Exclusions(files=frozenset({".env"}), gitignore=True)
        self.assertEqual(self.paste(rules=rules), {
            "project/py/.gitignore", "project/py/target/a", "project/py/.env", "project/other/.venv/d"
        })

    def test_lists_can_apply_in_addition_to_gitignore(self):
        self.create("target/a", "sub/target/b", ".env", "sub/.env", "a.log", "keep.log", "main")
        (self.source / ".gitignore").write_text("*.log\n!keep.log\n!.env\n!target/\n")
        rules = Exclusions(files=frozenset({".env"}), gitignore=True, keep_lists=True)
        self.assertEqual(self.paste(rules=rules), {
            "project/.gitignore", "project/keep.log", "project/main", "project/sub"
        })

    def test_git_folder_is_copied_when_it_is_not_listed(self):
        self.create(".git/HEAD", "a.log")
        (self.source / ".gitignore").write_text("*.log\n")
        self.assertEqual(self.paste(rules=Exclusions(frozenset(), gitignore=True)),
                         {"project/.git/HEAD", "project/.gitignore"})

    def test_option_is_off_by_default(self):
        self.create("a.log", "target/b")
        (self.source / ".gitignore").write_text("*.log\n")
        self.assertEqual(self.paste(rules=Exclusions()), {"project/.gitignore", "project/a.log"})

    def test_nested_files_override_outer_ones_and_ignored_trees_are_never_entered(self):
        self.create("a.log", "sub/a.log", "sub/b.tmp", "out/")
        os.mkfifo(self.source / "out/would-fail-if-visited")
        (self.source / ".gitignore").write_text("*.log\nout/\n!out/keep\n")
        (self.source / "sub/.gitignore").write_text("!a.log\n*.tmp\n")
        self.assertEqual(self.paste(), {"project/.gitignore", "project/sub/.gitignore", "project/sub/a.log"})

    def test_part_of_a_repository_uses_rules_from_parent_folders(self):
        self.create(".git/HEAD", "src/app/gen/x", "src/app/main", "src/gen/y", "src/a.log")
        (self.source / ".gitignore").write_text("*.log\n/src/app/gen\n")
        alias = self.root / "alias"
        alias.symlink_to(self.source / "src")
        for folder in (self.source / "src", alias):
            with self.subTest(folder):
                self.dest = self.root / f"from {folder.name}"
                self.dest.mkdir()
                self.assertEqual(self.paste(*(folder / name for name in ("app", "gen", "a.log"))),
                                 {"app/main", "gen/y"})

    def test_rules_stop_at_repository_boundaries(self):
        (self.root / ".gitignore").write_text("*\n")
        self.create(".git/HEAD", "a.log", "module/.git", "module/a.log", "module/target/b")
        (self.source / ".gitignore").write_text("*.log\n")
        self.assertEqual(self.paste(), {
            "project/.gitignore", "project/module/.git", "project/module/a.log"
        })

    def test_unusual_gitignore_entries_are_not_read(self):
        self.create("link/a", "folder/.gitignore/", "folder/a", "empty/target/b", "empty/a")
        (self.root / "rules").write_text("a\n")
        (self.source / "link/.gitignore").symlink_to("../../rules")
        (self.source / "empty/.gitignore").write_text("# no rules\n")
        self.assertEqual(self.paste(), {
            "project/link/.gitignore", "project/link/a", "project/folder/.gitignore",
            "project/folder/a", "project/empty/.gitignore", "project/empty/a"
        })
