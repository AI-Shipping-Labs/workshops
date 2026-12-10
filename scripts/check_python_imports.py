"""Reject Python imports that treat a source directory as a package."""

import ast
from pathlib import Path
import subprocess
import tokenize


def imports_src(node):
    if isinstance(node, ast.ImportFrom):
        return node.level == 0 and node.module.split(".")[0] == "src"
    if isinstance(node, ast.Import):
        return any(alias.name.split(".")[0] == "src" for alias in node.names)
    return False


def main():
    root = Path(__file__).resolve().parents[1]
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "*.py"], cwd=root,
    ).decode("utf-8").split("\0")

    failed = False
    for name in filter(None, tracked):
        path = root / name
        with tokenize.open(path) as source:
            tree = ast.parse(source.read(), filename=name)
        for node in ast.walk(tree):
            if imports_src(node):
                print(f"{name}:{node.lineno}: import the installed package by name instead of src")
                failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
