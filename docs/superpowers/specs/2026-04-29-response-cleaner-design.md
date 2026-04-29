# Design: Response Cleaner for AI Model Output

**Date:** 2026-04-29
**Scope:** `src/cuesub/response_cleaner.py` (new), minor updates to `ai_splitter.py` and `corrector.py`

## Problem

`ai_splitter.py` and `corrector.py` both call OpenAI-compatible chat completion APIs and parse JSON
from the `content` field. The current parsing is brittle: it only handles a single case of backtick
code fences. Models such as DeepSeek-R1, QwQ, Qwen, and Gemini may return:

- `<think>…</think>` or `<reasoning>…</reasoning>` blocks before the JSON
- Natural-language preamble / postamble around the JSON
- Code fences (` ```json … ``` ` or ` ``` … ``` `)
- JavaScript-style comments (`//`, `/* */`) inside the JSON

## Goals

1. Extract valid JSON reliably from any of the above output formats.
2. Share the logic between `ai_splitter.py` and `corrector.py` via a single module.
3. Keep the fast path (clean response) zero-overhead.
4. On failure: emit structured verbose logs then raise `ValueError` so existing retry logic takes over.

## Non-Goals

- Repairing structurally invalid JSON (missing brackets, wrong types, etc.).
- Changing retry counts, backoff logic, or fallback behaviour.
- Supporting streaming responses.

## New Module: `src/cuesub/response_cleaner.py`

### Public API

```python
def extract_json(raw: str, verbose: bool = False) -> str:
    """
    Extract a JSON string (object or array) from raw model output.

    Returns a string that can be passed directly to json.loads().
    Raises ValueError if no valid JSON can be extracted.
    """
```

### Strategy Pipeline

Strategies are tried in order; the first to succeed short-circuits the rest.

| # | Strategy | Description |
|---|---|---|
| 1 | `_try_direct` | `strip()` → `json.loads()` → verify `dict` or `list` |
| 2 | `_try_strip_reasoning` | Remove `<think>`/`<reasoning>` blocks (case-insensitive, multiline) + code fences → `json.loads()` |
| 3 | `_try_extract_boundary` | Locate first `[` or `{`, walk brackets to matching close, extract substring → `json.loads()` |
| 4 | `_try_strip_comments` | Strategy 2 cleanup + remove `//` line comments and `/* */` block comments + strategy 3 boundary extraction → `json.loads()` |

Each strategy function signature:
```python
def _try_<name>(text: str) -> str | None:
    # Returns cleaned JSON string on success, None on failure.
```

### Verbose Failure Logging

All logs go to `stderr` via the existing `_vlog` pattern.

Per-strategy failure (when strategy returns `None` or raises):
```
[JSON_EXTRACT_FAIL] strategy=<name> raw_len=<N> cleaned=<first 200 chars>
```

All strategies exhausted:
```
[JSON_EXTRACT_EXHAUSTED] raw_len=<N> raw=<first 200 chars>
```

After logging, raises `ValueError("could not extract JSON from response")`.

### Strategy Implementation Notes

**Strategy 2 — strip reasoning blocks:**
```python
import re
REASONING_BLOCK_RE = re.compile(
    r"<(think|reasoning)>.*?</\1>", re.IGNORECASE | re.DOTALL
)
CODE_FENCE_RE = re.compile(r"```[a-zA-Z]*\n?(.*?)```", re.DOTALL)
```

**Strategy 3 — boundary extraction:**
- Scan left-to-right for first `[` or `{`.
- Walk forward with a bracket counter (respecting string literals to avoid false bracket counts inside strings).
- Slice `text[start:end+1]` and attempt parse.

**Strategy 4 — strip comments:**
```python
LINE_COMMENT_RE = re.compile(r"(?<!:)//[^\n]*")   # avoids URL //
BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
```
Apply strategy 2 first, then remove comments, then apply strategy 3 boundary extraction.

## Changes to Existing Files

### `src/cuesub/ai_splitter.py`

Remove (lines 184–186):
```python
if stripped.startswith("```"):
    stripped = stripped.split("\n", 1)[-1]
    stripped = stripped.rsplit("```", 1)[0].strip()
```

Replace with:
```python
from cuesub.response_cleaner import extract_json
# ...
stripped = extract_json(content, verbose)
```

### `src/cuesub/corrector.py`

Replace:
```python
data = json.loads(content)
```

With:
```python
from cuesub.response_cleaner import extract_json
# ...
data = json.loads(extract_json(content, verbose))
```

## Testing

New file: `tests/test_response_cleaner.py`

### Unit Tests (per strategy function)

| Test | Strategy hit |
|---|---|
| Clean JSON array string | `_try_direct` |
| Clean JSON object string | `_try_direct` |
| JSON wrapped in `<think>` block | `_try_strip_reasoning` |
| JSON wrapped in `<reasoning>` block | `_try_strip_reasoning` |
| JSON inside ` ```json ``` ` fence | `_try_strip_reasoning` |
| JSON preceded by natural-language text | `_try_extract_boundary` |
| JSON followed by natural-language text | `_try_extract_boundary` |
| JSON with `//` line comments | `_try_strip_comments` |
| JSON with `/* */` block comments | `_try_strip_comments` |
| `<think>` + fence + comments combined | `_try_strip_comments` |
| Unparseable content | raises `ValueError` |

### Integration Tests

Verify `ai_splitter.py` and `corrector.py` correctly handle `<think>`-wrapped responses end-to-end
via existing `DummyResponse` test doubles.

### Regression

All existing tests in `test_ai_splitter.py` and `test_corrector.py` must continue to pass without
modification.
