"""Helpers for the caller's outputSchema."""

from __future__ import annotations

import copy
import re
from typing import Any

import jsonschema

# Keywords Claude structured outputs does not support; validated client-side instead.
_UNSUPPORTED = {
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
    "minLength", "maxLength", "pattern", "minItems", "maxItems", "uniqueItems",
    "minProperties", "maxProperties", "$schema", "$id", "default", "examples",
}


def _is_object(s: dict) -> bool:
    return s.get("type") == "object" or "properties" in s


def _is_array(s: dict) -> bool:
    return s.get("type") == "array" or "items" in s


def leaf_paths(schema: dict[str, Any] | None, prefix: str = "") -> list[str]:
    """Field paths the agent must fill, e.g. ['ceo', 'rounds[].amount']."""
    if not schema:
        return []
    if _is_object(schema):
        out: list[str] = []
        for name, sub in (schema.get("properties") or {}).items():
            path = f"{prefix}.{name}" if prefix else name
            out.extend(leaf_paths(sub, path) or [path])
        return out
    if _is_array(schema):
        items = schema.get("items") or {}
        sub = leaf_paths(items, f"{prefix}[]")
        return sub or [f"{prefix}[]"]
    return [prefix] if prefix else []


def field_descriptions(schema: dict[str, Any] | None, prefix: str = "") -> dict[str, str]:
    """Map leaf path -> 'type: description' to show the model what each field means."""
    out: dict[str, str] = {}
    if not schema:
        return out
    if _is_object(schema):
        for name, sub in (schema.get("properties") or {}).items():
            path = f"{prefix}.{name}" if prefix else name
            child = field_descriptions(sub, path)
            if child:
                out.update(child)
            else:
                out[path] = _describe(sub)
    elif _is_array(schema):
        child = field_descriptions(schema.get("items") or {}, f"{prefix}[]")
        out.update(child or {f"{prefix}[]": _describe(schema)})
    return out


def _describe(s: dict) -> str:
    t = s.get("type", "any")
    if isinstance(t, list):
        t = "|".join(t)
    desc = s.get("description", "")
    enum = s.get("enum")
    bits = [str(t)]
    if enum:
        bits.append(f"one of {enum}")
    if desc:
        bits.append(desc)
    return "; ".join(bits)


def to_strict(schema: dict[str, Any]) -> dict[str, Any]:
    """Make a caller schema acceptable to Claude structured outputs.

    - every object gets additionalProperties: false and all properties required
    - every leaf becomes nullable, so the model can say "not found" instead of guessing
    - unsupported keywords are dropped (validated afterwards with `validate`)
    """
    return _strict(copy.deepcopy(schema), root=True)


def _strict(s: Any, root: bool = False, nullable: bool = True) -> Any:
    if not isinstance(s, dict):
        return s
    s = {k: v for k, v in s.items() if k not in _UNSUPPORTED}
    if _is_object(s):
        props = {k: _strict(v) for k, v in (s.get("properties") or {}).items()}
        s["type"] = "object"
        s["properties"] = props
        s["required"] = list(props.keys())
        s["additionalProperties"] = False
        return s if root or not nullable else _nullable(s)
    if _is_array(s):
        s["type"] = "array"
        # Array elements are not nullable themselves (only their leaf fields are).
        s["items"] = _strict(s.get("items") or {"type": "string"}, nullable=False)
        return _nullable(s) if nullable else s
    if "anyOf" in s:
        s["anyOf"] = [_strict(x) for x in s["anyOf"]]
        return s
    return _nullable(s) if nullable else s


def _nullable(s: dict) -> dict:
    t = s.get("type")
    if t == "null" or (isinstance(t, list) and "null" in t):
        return s
    return {"anyOf": [s, {"type": "null"}]}


def lenient(schema: dict[str, Any]) -> dict[str, Any]:
    """Caller schema with nulls allowed everywhere (used for validation)."""
    def walk(s: Any) -> Any:
        if not isinstance(s, dict):
            return s
        s = dict(s)
        if "properties" in s:
            s["properties"] = {k: walk(v) for k, v in s["properties"].items()}
            s.pop("required", None)
        if "items" in s:
            s["items"] = walk(s["items"])
        if "anyOf" in s:
            s["anyOf"] = [walk(x) for x in s["anyOf"]]
        return {"anyOf": [s, {"type": "null"}]}
    return walk(copy.deepcopy(schema))


def validate(data: Any, schema: dict[str, Any]) -> list[str]:
    v = jsonschema.Draft202012Validator(lenient(schema))
    return [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in v.iter_errors(data)]


_PATH_TOKEN = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


def get_path(data: Any, path: str) -> Any:
    """Resolve 'companies[0].ceo' against data; returns None when missing."""
    cur = data
    for name, idx in _PATH_TOKEN.findall(path):
        if cur is None:
            return None
        if name:
            cur = cur.get(name) if isinstance(cur, dict) else None
        else:
            i = int(idx)
            cur = cur[i] if isinstance(cur, list) and i < len(cur) else None
    return cur


def concrete_leaf_paths(data: Any, prefix: str = "") -> list[str]:
    """All non-null leaf paths actually present in a filled answer."""
    if isinstance(data, dict):
        out: list[str] = []
        for k, v in data.items():
            out.extend(concrete_leaf_paths(v, f"{prefix}.{k}" if prefix else k))
        return out
    if isinstance(data, list):
        if data and all(not isinstance(x, (dict, list)) for x in data):
            return [prefix]  # list of scalars is grounded as one field
        out = []
        for i, v in enumerate(data):
            out.extend(concrete_leaf_paths(v, f"{prefix}[{i}]"))
        return out
    return [] if data is None else [prefix]
