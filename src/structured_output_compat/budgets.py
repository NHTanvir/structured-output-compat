"""Limits that apply to all tools in one Claude request, not to one schema.

Source (checked 2026-12-12):
  https://platform.claude.com/docs/en/build-with-claude/structured-outputs
"""

from typing import Any

from .walk import children

MAX_STRICT_TOOLS = 20
MAX_OPTIONAL = 24
MAX_UNIONS = 16


def count(schema: dict[str, Any]) -> tuple[int, int]:
    """Return (optional parameters, union-typed parameters) in one schema."""
    optional = unions = 0
    stack = [schema]
    while stack:
        node = stack.pop()
        properties = node.get("properties")
        if isinstance(properties, dict):
            optional += len(set(properties) - set(node.get("required", [])))
            for sub in properties.values():
                if isinstance(sub, dict) and ("anyOf" in sub or isinstance(sub.get("type"), list)):
                    unions += 1
        stack += [sub for _, sub in children(node, "")]
    return optional, unions


def check_request(schemas: list[dict[str, Any]]) -> list[str]:
    """Return the Claude strict-mode limits these tool schemas break together."""
    counts = [count(schema) for schema in schemas]
    used = (
        ("strict tools", len(schemas), MAX_STRICT_TOOLS),
        ("optional parameters", sum(optional for optional, _ in counts), MAX_OPTIONAL),
        ("union-typed parameters", sum(unions for _, unions in counts), MAX_UNIONS),
    )
    return [f"{total} {name}, the limit is {limit}" for name, total, limit in used if total > limit]
