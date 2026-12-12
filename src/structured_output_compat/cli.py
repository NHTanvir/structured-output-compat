"""Command line: ``structured-output-compat check|fix SCHEMA --target NAME``."""

import argparse
import importlib
import json
import os
import sys
from pathlib import Path
from typing import Any

from . import TARGETS, __version__, check, fix


def _read(source: str) -> Any:
    """Load a JSON file, stdin (``-``) or a Pydantic model (``module:Model``)."""
    if source == "-":
        return json.load(sys.stdin)
    if Path(source).exists():
        return json.loads(Path(source).read_text("utf-8"))
    module, separator, name = source.partition(":")
    if not separator:
        raise ValueError(f"no such file: {source}")
    sys.path.insert(0, os.getcwd())
    return getattr(importlib.import_module(module), name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="structured-output-compat", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    checker = commands.add_parser("check", help="list what a provider would reject")
    checker.add_argument("--target", default="all", choices=["all", *TARGETS])
    fixer = commands.add_parser("fix", help="print a fixed schema")
    fixer.add_argument("--target", required=True, choices=list(TARGETS))
    fixer.add_argument("--allow-lossy", action="store_true", help="also move constraints into descriptions")
    for sub in (checker, fixer):
        sub.add_argument("schema", help="JSON file, - for stdin, or module:Model")
    args = parser.parse_args(argv)

    try:
        schema = _read(args.schema)
        if args.command == "fix":
            result = fix(schema, args.target, allow_lossy=args.allow_lossy)
            print(json.dumps(result.schema, indent=2, ensure_ascii=False))
            for issue in result.remaining:
                print(f"left: {issue}", file=sys.stderr)
            return 1 if result.remaining else 0
        failed = False
        for target in TARGETS if args.target == "all" else [args.target]:
            issues = check(schema, target)
            failed = failed or bool(issues)
            print(f"{target}: {len(issues)} problem(s)" if issues else f"{target}: ok")
            for issue in issues:
                print(f"  {issue}")
        return 1 if failed else 0
    except (OSError, ValueError, TypeError, ImportError, AttributeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
