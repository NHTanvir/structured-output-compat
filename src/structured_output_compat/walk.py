"""Visit every subschema without recursion, and follow local $refs."""

from collections.abc import Iterator
from typing import Any

_MAPS = ("properties", "patternProperties", "$defs", "definitions")
_LISTS = ("anyOf", "oneOf", "allOf", "prefixItems")
_SINGLE = ("items", "additionalProperties", "not", "if", "then", "else", "contains")


def join(pointer: str, *parts: object) -> str:
    """Extend a JSON Pointer, escaping ``~`` and ``/``."""
    return pointer + "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in parts)


def children(node: dict[str, Any], pointer: str) -> Iterator[tuple[str, dict[str, Any]]]:
    for key in _MAPS:
        if isinstance(node.get(key), dict):
            for name, sub in node[key].items():
                if isinstance(sub, dict):
                    yield join(pointer, key, name), sub
    for key in _LISTS:
        if isinstance(node.get(key), list):
            for number, sub in enumerate(node[key]):
                if isinstance(sub, dict):
                    yield join(pointer, key, number), sub
    for key in _SINGLE:
        if isinstance(node.get(key), dict):
            yield join(pointer, key), node[key]


def resolve(root: dict[str, Any], ref: str) -> dict[str, Any] | None:
    """Return the schema a local ``#/...`` reference points to."""
    if ref == "#":
        return root
    if not ref.startswith("#/"):
        return None
    node: Any = root
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node if isinstance(node, dict) else None


def _refs(node: dict[str, Any]) -> set[str]:
    found, stack = set(), [node]
    while stack:
        current = stack.pop()
        if isinstance(current.get("$ref"), str):
            found.add(current["$ref"])
        stack += [
            sub for pointer, sub in children(current, "") if not pointer.startswith(("/$defs", "/definitions"))
        ]
    return found


def recursive_refs(root: dict[str, Any]) -> set[str]:
    """References that lead back to themselves."""
    graph: dict[str, set[str]] = {}
    todo = list(_refs(root) | {"#"})
    while todo:
        ref = todo.pop()
        if ref not in graph:
            target = resolve(root, ref)
            graph[ref] = _refs(target) if target is not None else set()
            todo += graph[ref]
    loops = set()
    for start in graph:
        seen: set[str] = set()
        stack = list(graph[start])
        while stack:
            ref = stack.pop()
            if ref == start:
                loops.add(start)
                break
            if ref not in seen:
                seen.add(ref)
                stack += graph[ref]
    return loops
