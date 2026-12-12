"""What each provider rejects, and how to fix it.

Sources (checked 2026-12-12):
  openai-strict     https://developers.openai.com/api/docs/guides/structured-outputs
  anthropic-strict  https://platform.claude.com/docs/en/build-with-claude/structured-outputs
  gemini-openapi    https://aistudio.google.com/api-reference/generate-content
"""

import json
from collections.abc import Callable, Iterator
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from .walk import resolve

Node = dict[str, Any]


@dataclass(frozen=True)
class Finding:
    code: str
    message: str
    fix: Callable[[], None] | None = None
    lossy: bool = False


@dataclass(frozen=True)
class Context:
    root: Node
    loops: set[str]


_FORMATS = {"date-time", "time", "date", "duration", "email", "hostname", "ipv4", "ipv6", "uuid"}
_OPENAI_NO = ("allOf", "not", "dependentRequired", "dependentSchemas", "if", "then", "else")
_CLAUDE_NO = (
    "not", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
    "minLength", "maxLength", "maxItems", "uniqueItems", "contains", "minContains", "maxContains",
)  # fmt: skip
_GEMINI_YES = {
    "type", "format", "title", "description", "nullable", "enum", "maxItems", "minItems",
    "properties", "required", "minProperties", "maxProperties", "minLength", "maxLength",
    "pattern", "example", "anyOf", "propertyOrdering", "default", "items", "minimum", "maximum",
}  # fmt: skip


def _is_object(node: Node) -> bool:
    kind = node.get("type")
    return kind == "object" or "properties" in node or (isinstance(kind, list) and "object" in kind)


def _to_description(node: Node, key: str) -> None:
    note = f"({key}: {json.dumps(node.pop(key), ensure_ascii=False)})"
    node["description"] = f"{node['description']} {note}" if node.get("description") else note


def _moved(node: Node, key: str, code: str) -> Finding:
    return Finding(code, f"{key!r} is not supported", lambda: _to_description(node, key), lossy=True)


def _closed(node: Node) -> Iterator[Finding]:
    if _is_object(node) and node.get("additionalProperties") is not False:
        yield Finding(
            "SO102",
            "'additionalProperties' must be false",
            lambda: node.update(additionalProperties=False),
            lossy="additionalProperties" in node,
        )


def _one_of(node: Node) -> Iterator[Finding]:
    if "oneOf" in node and "anyOf" not in node:
        yield Finding(
            "SO104", "'oneOf' is not supported", lambda: node.update(anyOf=node.pop("oneOf")), lossy=True
        )


def _make_nullable(node: Node) -> None:
    kind = node.get("type")
    if isinstance(kind, str) and kind != "null":
        node["type"] = [kind, "null"]
    elif isinstance(kind, list) and "null" not in kind:
        node["type"] = [*kind, "null"]
    elif kind is None and {"type": "null"} not in node.get("anyOf", []):
        inner = {key: node.pop(key) for key in list(node) if key not in ("title", "description", "default")}
        node["anyOf"] = [inner, {"type": "null"}]
    if isinstance(node.get("enum"), list) and None not in node["enum"]:
        node["enum"] = [*node["enum"], None]


def openai_strict(node: Node, pointer: str, context: Context) -> Iterator[Finding]:
    if pointer == "" and (node.get("type") != "object" or "anyOf" in node):
        yield Finding("SO101", "the root must be an object, not anyOf")
    yield from _closed(node)
    properties = node.get("properties")
    if isinstance(properties, dict):
        optional = [name for name in properties if name not in node.get("required", [])]
        if optional:

            def require() -> None:
                node["required"] = list(properties)
                for name in optional:
                    if isinstance(properties[name], dict):
                        _make_nullable(properties[name])

            yield Finding("SO103", f"every property must be required, missing: {', '.join(optional)}", require)
    yield from _one_of(node)
    for key in _OPENAI_NO:
        if key in node:
            yield _moved(node, key, "SO105")
    if "format" in node and node["format"] not in _FORMATS:
        yield _moved(node, "format", "SO106")


def anthropic_strict(node: Node, pointer: str, context: Context) -> Iterator[Finding]:
    yield from _closed(node)
    yield from _one_of(node)
    for key in _CLAUDE_NO:
        if key in node:
            yield _moved(node, key, "SO105")
    if node.get("minItems", 0) > 1:
        yield _moved(node, "minItems", "SO105")
    if "format" in node and node["format"] not in _FORMATS | {"uri"}:
        yield _moved(node, "format", "SO106")
    ref = node.get("$ref")
    if isinstance(ref, str):
        if ref in context.loops:
            yield Finding("SO107", f"recursive schema: {ref}")
        elif resolve(context.root, ref) is None:
            yield Finding("SO108", f"can't resolve {ref}")


def gemini_openapi(node: Node, pointer: str, context: Context) -> Iterator[Finding]:
    ref = node.get("$ref")
    if isinstance(ref, str):
        target = resolve(context.root, ref)
        if ref in context.loops or target is None:
            yield Finding("SO107" if target else "SO108", f"can't inline {ref}")
        else:

            def inline() -> None:
                extra = {key: value for key, value in node.items() if key != "$ref"}
                node.clear()
                node.update(deepcopy(target) | extra)

            yield Finding("SO109", "'$ref' is not supported", inline)
        return
    kind = node.get("type")
    if isinstance(kind, list):
        rest = [name for name in kind if name != "null"]
        if len(rest) == 1:
            yield Finding(
                "SO110", "'type' can't be a list", lambda: node.update(type=rest[0], nullable=len(kind) > 1)
            )
        else:
            yield Finding("SO110", "'type' can't be a list, use anyOf")
    branches = node.get("anyOf")
    if isinstance(branches, list) and {"type": "null"} in branches:

        def nullable() -> None:
            rest = [branch for branch in branches if branch != {"type": "null"}]
            node["nullable"] = True
            if len(rest) == 1:
                del node["anyOf"]
                node.update(rest[0] | node)
            else:
                node["anyOf"] = rest

        yield Finding("SO111", "use 'nullable' instead of a null branch", nullable)
    yield from _one_of(node)
    if isinstance(node.get("const"), str):
        yield Finding("SO112", "'const' is not supported", lambda: node.update(enum=[node.pop("const")]))
    if any(not isinstance(value, str) for value in node.get("enum", [])):
        yield Finding("SO113", "enum values must be strings")
    if kind == "object" and not node.get("properties"):
        yield Finding("SO114", "'properties' should be non-empty for OBJECT type")
    for key in [key for key in node if key not in _GEMINI_YES]:
        if key in ("$schema", "$defs", "definitions"):
            yield Finding("SO109", f"{key!r} is not supported", lambda key=key: node.pop(key))
        elif key == "additionalProperties":
            yield Finding("SO105", f"{key!r} is not supported", lambda key=key: node.pop(key), lossy=True)
        elif not (key == "const" and isinstance(node[key], str)) and not (key == "oneOf" and "anyOf" not in node):
            yield _moved(node, key, "SO105")


TARGETS = {
    "openai-strict": openai_strict,
    "anthropic-strict": anthropic_strict,
    "gemini-openapi": gemini_openapi,
}
