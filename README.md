# structured-output-compat

`structured-output-compat` is a Python library and CLI that checks and fixes JSON Schemas for OpenAI, Gemini and Claude.

One Pydantic model can get three different verdicts:

- OpenAI strict mode: `'additionalProperties' is required to be supplied and to be false`
- Gemini function parameters: `should be non-empty for OBJECT type`
- Claude strict mode: rejects `oneOf`, `minLength`, `maximum` and recursion

This tool finds those problems before you send the request, and fixes the ones that are safe to fix.

## Install

```bash
pip install git+https://github.com/NHTanvir/structured-output-compat
```

Python 3.11+, no dependencies. Pydantic models work if you have Pydantic installed.

## Use it in code

```python
from structured_output_compat import check, fix

for issue in check(MyModel, "openai-strict"):
    print(issue)

result = fix(MyModel, "openai-strict")
result.schema      # send this
result.changes     # what was changed
result.remaining   # what you still have to fix yourself
```

Targets: `openai-strict`, `anthropic-strict` and `gemini-openapi` (function `parameters` and `responseSchema`).

Some fixes lose information, such as moving `minLength` into the description. Those only run with `allow_lossy=True`.

In a test suite:

```python
from structured_output_compat import assert_compatible

def test_schema():
    assert_compatible(MyModel, "openai-strict", "anthropic-strict")
```

Claude also limits all strict tools in one request together. `check_request` counts them:

```python
from structured_output_compat.budgets import check_request

check_request([tool["input_schema"] for tool in tools])
```

## Use it from the shell

```bash
structured-output-compat check schema.json                         # all targets
structured-output-compat check myapp.models:User --target openai-strict
structured-output-compat fix schema.json --target gemini-openapi --allow-lossy
```

Exit codes: `0` ok, `1` problems found or left, `2` bad input.

## Limits

The rules come from the providers' docs, checked on 2026-12-12. Providers change them, so a clean result is not a guarantee. The tool never calls an API.

## License

MIT
