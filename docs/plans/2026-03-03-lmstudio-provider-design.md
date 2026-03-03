# LM Studio Provider Design

## Goal

Add LM Studio as a first-class LLM provider (`provider: lmstudio`), mirroring the Ollama pattern with sensible defaults and TOOLS→JSON fallback.

## Usage

```yaml
llm:
  provider: lmstudio
  model: qwen2.5-7b-instruct  # Whatever model is loaded in LM Studio
```

## Changes

### `doc2json/core/extraction/__init__.py`

1. **`_get_client()`** — Add `elif self.provider == "lmstudio":` after the Ollama block:
   - Default `base_url` to `http://localhost:1234/v1`
   - Default `api_key` to `"lm-studio"` (client requires a value but LM Studio ignores it)
   - Init via `instructor.from_openai(OpenAI(...), mode=instructor.Mode.TOOLS)`
   - Store `_lmstudio_base_url` and `_lmstudio_api_key` for fallback
   - Requires `openai` package (same as Ollama)

2. **`_fallback_to_json_mode()`** — Extend to handle `lmstudio` alongside `ollama`.

3. **Supported providers error message** — Add `lmstudio` to the list.

### `docs/models.md`

Add LM Studio section under "Private / Local Providers" after Ollama with config example and setup instructions.

### `doc2json.yml`

Add commented LM Studio config example.

### `tests/test_private_llm.py`

Add test for LM Studio client initialization.

## Not Changed

- `config/loader.py` — already passes provider string through
- `pyproject.toml` — reuses existing `openai` optional dependency
- CLI — no new commands
- `.env.example` — LM Studio needs no API keys
