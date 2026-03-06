# Consolidate schema_generator.py LLM calls

**Date:** 2026-03-06
**Status:** Approved

## Problem

`schema_generator.py` has 8 duplicated provider-branching call sites (4 providers x 2 functions). Provider quirks like Qwen3's thinking mode must be patched in every branch. Adding a provider means touching 2+ places. The current lmstudio support is broken because thinking models return structured JSON instead of Python code.

## Design

### New private functions in `schema_generator.py`

**`_raw_text_completion(provider, model, prompt, api_key, base_url) -> str`**

Single function handles all provider branching:
- `anthropic` - `Anthropic.messages.create()`
- `openai` - `OpenAI.chat.completions.create()`
- `gemini` - `genai.GenerativeModel.generate_content()`
- `ollama`/`lmstudio` - `OpenAI` client with default base URLs, plus `extra_body={"chat_template_kwargs": {"enable_thinking": False}}`

**`_clean_code_response(text) -> str`**

Model-agnostic output cleaning applied to every response:
1. Strip `<think>...</think>` XML blocks
2. Strip markdown code fences
3. Return clean text

### Changes to existing functions

`generate_suggested_schema` and `design_initial_schema` shrink to: build prompt, call `_raw_text_completion`, return result.

### Removals

- `response_format={"type": "text"}` hack
- System message hack
- Duplicated markdown-stripping logic (two slightly different implementations)

### Out of scope

No changes to `extraction/__init__.py`. It uses instructor which handles thinking mode via structured output layer.

## Implementation steps

1. Add `_clean_code_response()` helper
2. Add `_raw_text_completion()` helper
3. Rewrite `generate_suggested_schema()` to use helper
4. Rewrite `design_initial_schema()` to use helper
5. Run tests, verify
