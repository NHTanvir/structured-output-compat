import copy
import unittest

from structured_output_compat import TARGETS, assert_compatible, check, fix
from structured_output_compat.walk import recursive_refs

USER = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "minLength": 2},
        "role": {"oneOf": [{"const": "admin"}, {"const": "guest"}]},
        "home": {"$ref": "#/$defs/Address"},
        "nick": {"anyOf": [{"type": "string"}, {"type": "null"}]},
    },
    "required": ["name"],
    "$defs": {"Address": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}},
}
TREE = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"child": {"$ref": "#"}},
    "required": ["child"],
}


def codes(issues):
    return {issue.code for issue in issues}


class Compat(unittest.TestCase):
    def test_lossy_fix_clears_every_target(self):
        for target in TARGETS:
            before = copy.deepcopy(USER)
            result = fix(USER, target, allow_lossy=True)
            self.assertEqual(USER, before)
            self.assertEqual(result.remaining, [], target)
            self.assertEqual(fix(result.schema, target, allow_lossy=True).changes, [], target)

    def test_openai_makes_optional_properties_nullable(self):
        schema = {"type": "object", "properties": {"a": {"type": "string", "enum": ["x"]}}}
        fixed = fix(schema, "openai-strict").schema
        self.assertEqual(fixed["required"], ["a"])
        self.assertEqual(fixed["properties"]["a"], {"type": ["string", "null"], "enum": ["x", None]})
        self.assertIs(fixed["additionalProperties"], False)

    def test_lossy_changes_need_permission(self):
        result = fix(USER, "anthropic-strict")
        self.assertIn("SO105", codes(result.remaining))
        self.assertEqual(result.schema["properties"]["name"]["minLength"], 2)
        lossy = fix(USER, "anthropic-strict", allow_lossy=True).schema
        self.assertEqual(lossy["properties"]["name"]["description"], "(minLength: 2)")

    def test_gemini_inlines_refs_and_nullables(self):
        fixed = fix(USER, "gemini-openapi", allow_lossy=True).schema
        self.assertNotIn("$defs", fixed)
        self.assertEqual(fixed["properties"]["home"]["properties"]["city"], {"type": "string"})
        self.assertEqual(fixed["properties"]["nick"], {"nullable": True, "type": "string"})

    def test_gemini_empty_object(self):
        self.assertIn("SO114", codes(check({"type": "object"}, "gemini-openapi")))

    def test_recursion(self):
        self.assertEqual(recursive_refs(TREE), {"#"})
        self.assertEqual(codes(check(TREE, "anthropic-strict")), {"SO107"})
        self.assertEqual(codes(check(TREE, "openai-strict")), set())
        self.assertIn("SO107", codes(fix(TREE, "gemini-openapi", allow_lossy=True).remaining))

    def test_root_must_be_an_object(self):
        self.assertIn("SO101", codes(check({"type": "array", "items": {"type": "string"}}, "openai-strict")))

    def test_pydantic_style_input_and_assert(self):
        class Model:
            @staticmethod
            def model_json_schema():
                return {"type": "object", "properties": {"a/b": {"type": "string", "format": "uri"}}}

        with self.assertRaisesRegex(AssertionError, "SO106 at /properties/a~1b"):
            assert_compatible(Model, "openai-strict")

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            check({}, "nope")
        with self.assertRaises(TypeError):
            check("text", "openai-strict")


if __name__ == "__main__":
    unittest.main()
