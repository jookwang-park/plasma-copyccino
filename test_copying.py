import os
import unittest
from concurrent.futures import CancelledError
from pathlib import Path
from tempfile import TemporaryDirectory

from copying import Exclusions, copy_items


class CopyTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir="/var/tmp")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "A"
        self.dest = self.root / "B"
        self.source.mkdir()
        self.dest.mkdir()

    def test_excluded_trees_are_never_entered(self):
        for name in ("target", "sub/targets", "sub/.git", "node_modules"):
            folder = self.source / name
            folder.mkdir(parents=True)
            os.mkfifo(folder / "would-fail-if-visited")
        (self.source / "sub/target").write_text("file")
        (self.source / "Target").mkdir()
        (self.source / ".gitignore").touch()
        copy_items([self.source], self.dest, Exclusions())
        result = self.dest / "A"
        self.assertEqual(set(p.relative_to(result).as_posix() for p in result.rglob("*")),
                         {"sub", "sub/target", "Target", ".gitignore"})
        self.assertEqual((result / "sub/target").read_text(), "file")

    def test_custom_rules_are_literal_and_apply_to_all_selections(self):
        rules = Exclusions.parse("Café data/\n\n[build]", ".env\n*.txt")
        for name in ("Café data", "[build]", "b", "target", "sub/.env"):
            (self.source / name).mkdir(parents=True)
        for name in ("sub/one.txt", "sub/*.txt", ".env"):
            (self.source / name).touch()
        extra = self.root / "Café 🐬 #%.txt"
        extra.touch()
        copied = copy_items([self.source, self.source / ".env", extra], self.dest, rules)
        self.assertEqual(copied, [self.dest / "A", self.dest / extra.name])
        result = self.dest / "A"
        self.assertEqual({p.name for p in result.iterdir()}, {"b", "target", "sub"})
        self.assertEqual({p.name for p in (result / "sub").iterdir()}, {".env", "one.txt"})

    def test_reject_paths_in_rules(self):
        for invalid in ("/", ".", "..", "a/b", "/home", "a//"):
            with self.subTest(invalid), self.assertRaises(ValueError):
                Exclusions.parse(invalid, "")
        with self.assertRaises(ValueError):
            Exclusions.parse("", "file/")

    def test_conflicts_do_not_merge_or_overwrite(self):
        (self.dest / "A").mkdir()
        (self.dest / "A (1)").symlink_to("missing")
        (self.source / "keep").touch()
        file = self.root / "info.txt"
        file.write_text("new")
        (self.dest / file.name).write_text("old")
        copy_items([self.source, file], self.dest, Exclusions())
        self.assertTrue((self.dest / "A (2)/keep").exists())
        self.assertFalse((self.dest / "A/keep").exists())
        self.assertEqual((self.dest / "info.txt").read_text(), "old")
        self.assertEqual((self.dest / "info (1).txt").read_text(), "new")

    def test_links_are_copied_without_following(self):
        (self.source / "loop").symlink_to(".")
        (self.source / "broken").symlink_to("../missing")
        copy_items([self.source], self.dest, Exclusions())
        self.assertEqual(os.readlink(self.dest / "A/loop"), ".")
        self.assertEqual(os.readlink(self.dest / "A/broken"), "../missing")

    def test_destination_inside_source_is_rejected_before_copying(self):
        (self.source / "nested").mkdir()
        alias = self.root / "alias"
        alias.symlink_to(self.source / "nested")
        for dest in (self.source, self.source / "nested", alias):
            with self.subTest(dest), self.assertRaises(ValueError):
                copy_items([self.dest, self.source], dest, Exclusions())
            self.assertFalse((dest / "B").exists())

    def test_cancel_removes_partial_file(self):
        file = self.source / "big"
        file.write_bytes(b"x" * (2 * 1024 * 1024))

        def cancel_after_write(_):
            output = self.dest / "big"
            if output.exists() and output.stat().st_size:
                raise CancelledError

        with self.assertRaises(CancelledError):
            copy_items([file], self.dest, Exclusions(), cancel_after_write)
        self.assertFalse((self.dest / "big").exists())
        self.assertEqual(file.stat().st_size, 2 * 1024 * 1024)
