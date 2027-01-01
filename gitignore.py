"""Apply .gitignore files the way Git does, without running Git."""

import codecs
import os
import re
import string
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple


_NAMED_SET = re.compile(rb"\[:([^\]]*):\]")
_NAMED_SETS = {
    name: {code for code in range(128) if test(chr(code))} for name, test in {
        b"alnum": str.isalnum,
        b"alpha": str.isalpha,
        b"blank": " \t".__contains__,
        b"cntrl": lambda char: not char.isprintable(),
        b"digit": str.isdigit,
        b"graph": lambda char: char.isprintable() and char != " ",
        b"lower": str.islower,
        b"print": str.isprintable,
        b"punct": string.punctuation.__contains__,
        b"space": string.whitespace.__contains__,
        b"upper": str.isupper,
        b"xdigit": string.hexdigits.__contains__,
    }.items()
}


class Rule(NamedTuple):
    pattern: re.Pattern
    negated: bool
    directory: bool
    anchored: bool


def _translate_set(glob: bytes, i: int) -> tuple[bytes, int]:
    """Translate the set whose "[" precedes i and return the index after it."""
    negated = glob[i] in b"!^"
    i += negated
    start = i
    members = set()
    previous = None
    while i == start or glob[i] != ord("]"):
        if named := _NAMED_SET.match(glob, i):
            members |= _NAMED_SETS[named[1]]
            previous = None
            i = named.end()
            continue
        is_range = glob[i] == ord("-") and previous is not None and glob[i + 1] != ord("]")
        i += is_range
        if glob[i] == ord("\\"):
            i += 1
        if is_range:
            members.update(range(previous, glob[i] + 1))
            previous = None
        else:
            previous = glob[i]
            members.add(previous)
        i += 1
    if negated:
        members = set(range(256)) - members
    members.discard(ord("/"))
    if not members:
        return b"(?!)", i + 1
    return b"[" + b"".join(b"\\x%02x" % code for code in sorted(members)) + b"]", i + 1


def _translate(glob: bytes) -> bytes:
    """Return a regular expression. Raise LookupError for a malformed pattern."""
    regex = b""
    i = 0
    while i < len(glob):
        char = glob[i:i + 1]
        i += 1
        if char == b"*":
            start = i - 1
            while glob[i:i + 1] == b"*":
                i += 1
            # Two asterisks cross folders only when they fill a whole path component.
            whole = glob[:start].endswith(b"/") or start == 0
            if i - start == 1 or not whole or glob[i:i + 1] not in (b"", b"/"):
                regex += b"[^/]*"
            elif i == len(glob):
                regex += b".*"
            else:
                regex += b"(?:.*/)?"
                i += 1
        elif char == b"?":
            regex += b"[^/]"
        elif char == b"[":
            translated, i = _translate_set(glob, i)
            regex += translated
        elif char == b"\\":
            regex += re.escape(bytes([glob[i]]))
            i += 1
        else:
            regex += re.escape(char)
    return regex


def _parse_line(line: bytes) -> Rule | None:
    if line.startswith(b"#"):
        return None
    glob = line.rstrip(b" ")
    if (len(glob) - len(glob.rstrip(b"\\"))) % 2:
        # The last backslash escapes the space that follows it.
        glob = line[:len(glob) + 1]
    negated = glob.startswith(b"!")
    glob = glob[negated:]
    directory = glob.endswith(b"/")
    glob = glob.removesuffix(b"/")
    anchored = b"/" in glob
    glob = glob.removeprefix(b"/")
    if not glob:
        return None
    try:
        pattern = re.compile(_translate(glob), re.DOTALL)
    except LookupError:
        return None  # Git never matches an unfinished set or escape.
    return Rule(pattern, negated, directory, anchored)


def _read_rules(file: Path) -> tuple[Rule, ...]:
    # Git does not follow a .gitignore that is a symbolic link.
    if file.is_symlink() or not file.is_file():
        return ()
    content = file.read_bytes().removeprefix(codecs.BOM_UTF8)
    lines = (line.removesuffix(b"\r") for line in content.split(b"\n"))
    return tuple(rule for line in lines if (rule := _parse_line(line)))


@dataclass(frozen=True)
class GitIgnore:
    """The rules that apply to the items directly inside one folder.

    Each level holds the rules of one .gitignore and the path from that file to
    the folder, outermost first. Names stay bytes because Git matches bytes.
    """
    levels: tuple[tuple[bytes, tuple[Rule, ...]], ...] = ()

    @classmethod
    def inside(cls, folder: Path) -> "GitIgnore":
        """Collect the rules from the root of the enclosing repository down to folder."""
        folder = folder.resolve(strict=True)
        chain = [folder, *folder.parents]
        for depth, parent in enumerate(chain):
            if os.path.lexists(parent / ".git"):
                scope = cls()
                for entered in reversed(chain[:depth + 1]):
                    scope = scope.enter(entered)
                return scope
        return cls()

    def enter(self, folder: Path) -> "GitIgnore":
        """Return the rules for the contents of a folder that is directly inside this one."""
        levels = ()
        if not os.path.lexists(folder / ".git"):
            # A nested repository does not inherit rules.
            name = os.fsencode(folder.name) + b"/"
            levels = tuple((path + name, rules) for path, rules in self.levels)
        if rules := _read_rules(folder / ".gitignore"):
            levels += ((b"", rules),)
        return GitIgnore(levels)

    def __bool__(self):
        return bool(self.levels)

    def ignores(self, name: str, directory: bool) -> bool:
        """The last matching rule in the closest .gitignore decides."""
        name = os.fsencode(name)
        for path, rules in reversed(self.levels):
            for rule in reversed(rules):
                if rule.directory and not directory:
                    continue
                if rule.pattern.fullmatch(path + name if rule.anchored else name):
                    return not rule.negated
        return False
