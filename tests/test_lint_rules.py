"""Ruff and ty still report known bad code, so a setting that stopped working can't go unnoticed."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
from typing import override
import unittest


class LintRules(unittest.TestCase):
    @override
    def setUp(self) -> None:
        self.root = Path(__file__).parents[1]
        self.tools = tomllib.loads((self.root / "pyproject.toml").read_text())["tool"]

    def read_errors(self, program: str, *arguments: str, source: str | None = None) -> str:
        completed = subprocess.run(
            [Path(sys.executable).with_name(program), *arguments],
            cwd=self.root,
            text=True,
            capture_output=True,
            check=False,
            input=source,
        )
        self.assertEqual(completed.returncode, 1, completed.stderr)
        return completed.stdout

    def test_ruff_reports_every_banned_import(self) -> None:
        banned = self.tools["ruff"]["lint"]["flake8-tidy-imports"]["banned-api"]
        source = "".join(
            f"from {package} import {name}\n" if package else f"import {name}\n"
            for package, _, name in (key.rpartition(".") for key in banned)
        )
        findings = self.read_errors("ruff", "check", "--output-format=concise", "-", source=source)
        self.assertEqual({name for name in banned if f"TID251 `{name}` is banned" not in findings}, set())

    def test_ty_reports_every_rule_that_is_an_error(self) -> None:
        # Inside the project, or ty doesn't read its settings.
        folder = Path(self.enterContext(TemporaryDirectory(dir=self.root)))
        (folder / "incomplete.py").write_text("import random\nif random.random() > 0.5:\n    sometimes='yes'\n")
        example = folder / "sample.py"
        example.write_text(
            """
import random
from typing import cast
from incomplete import sometimes

class Parent:
    def get_number(self) -> int:
        return 1

class Child(Parent):
    def get_number(self) -> int:
        return 2

class Partial:
    if random.random() > 0.5:
        enabled = True

def check_value(value: bytes) -> None:
    if value[0] != b"x":
        raise ValueError(value)

def read_missing(names: list) -> str:
    if random.random() > 0.5:
        text = str(Partial.enabled)
    return text

def get_text(value: int) -> str:
    return cast(str, value)

def read_ignored() -> int:
    return unknown  # ty: ignore

def get_extra_ignore() -> int:
    return 1  # ty: ignore[invalid-explicit-return]
"""
        )
        errors = self.read_errors(
            "ty", "check", "--output-format=concise", "--extra-search-path", str(folder), str(example)
        )
        rules = {name for name, level in self.tools["ty"]["rules"].items() if level == "error"}
        self.assertEqual({name for name in rules if f"error[{name}]" not in errors}, set())


if __name__ == "__main__":
    unittest.main()
