"""Check and fix JSON Schemas for OpenAI strict mode, Claude and Gemini."""

from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from .rules import TARGETS, Context
from .walk import children, recursive_refs

__version__ = "0.1.0"
__all__ = ["TARGETS", "FixResult", "Issue", "assert_compatible", "check", "fix"]


@dataclass(frozen=True)
class Issue:
    code: str
    pointer: str
    message: str
    fixable: str  # "yes", "lossy" or "no"

    def __str__(self) -> str:
        return f"{self.code} at {self.pointer or '/'}: {self.message} [fixable: {self.fixable}]"


@dataclass(frozen=True)
class FixResult:
    schema: dict[str, Any]
    changes: list[Issue]
    remaining: list[Issue]


def _load(source: Any) -> dict[str, Any]:
    if hasattr(source, "model_json_schema"):
        source = source.model_json_schema()
    elif hasattr(source, "json_schema"):  # pydantic.TypeAdapter
        source = source.json_schema()
    if not isinstance(source, dict):
        raise TypeError("expected a JSON Schema dict or a Pydantic model")
    return deepcopy(source)


def _run(root: dict[str, Any], target: str, mode: str) -> list[Issue]:
    """Walk the schema. ``mode`` is "check", "safe" or "lossy"."""
    if target not in TARGETS:
        raise ValueError(f"unknown target {target!r}, expected one of: {', '.join(TARGETS)}")
    # $ref targets must stay readable while the tree is being edited
    context = Context(deepcopy(root), recursive_refs(root))
    issues: list[Issue] = []
    stack = [("", root)]
    while stack:
        pointer, node = stack.pop()
        while True:
            applied = False
            for finding in TARGETS[target](node, pointer, context):
                fixable = "no" if finding.fix is None else "lossy" if finding.lossy else "yes"
                issue = Issue(finding.code, pointer, finding.message, fixable)
                if mode == "check":
                    issues.append(issue)
                elif finding.fix and (mode == "lossy" or not finding.lossy):
                    finding.fix()
                    issues.append(issue)
                    applied = True
                    break  # the node changed, look at it again
            if not applied:
                break
        stack += reversed(list(children(node, pointer)))
    return issues


def check(schema: Any, target: str) -> list[Issue]:
    """Return everything ``target`` would reject."""
    return _run(_load(schema), target, "check")


def fix(schema: Any, target: str, *, allow_lossy: bool = False) -> FixResult:
    """Return a fixed copy, the changes made, and what is left to fix by hand."""
    fixed = _load(schema)
    changes = _run(fixed, target, "lossy" if allow_lossy else "safe")
    return FixResult(fixed, changes, check(fixed, target))


def assert_compatible(schema: Any, *targets: str) -> None:
    """Fail a test when a schema has problems. Checks all targets by default."""
    problems = [f"{target}: {issue}" for target in targets or TARGETS for issue in check(schema, target)]
    if problems:
        raise AssertionError("schema is not compatible:\n" + "\n".join(problems))
