# LM Studio Provider Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add LM Studio as a first-class LLM provider (`provider: lmstudio`) with sensible defaults and TOOLS→JSON fallback.

**Architecture:** Mirror the existing Ollama provider pattern — an `elif` branch in `_get_client()` that uses the OpenAI SDK pointed at LM Studio's local server, with automatic fallback from TOOLS to JSON mode when a model doesn't support function calling.

**Tech Stack:** Python, openai SDK, instructor library (all already dependencies)

---

### Task 1: Add LM Studio tests

**Files:**
- Modify: `tests/test_private_llm.py`

**Step 1: Write the failing tests**

Add these tests after the existing Ollama tests at the end of `tests/test_private_llm.py`:

```python
LMSTUDIO_CONFIG_YAML = """
schemas:
  - example

llm:
  provider: lmstudio
  model: qwen2.5-7b-instruct
  base_url: http://localhost:1234/v1
  api_key: lm-studio
"""

def test_lmstudio_config_parsing(tmp_path):
    config_file = tmp_path / "doc2json.yml"
    config_file.write_text(LMSTUDIO_CONFIG_YAML)

    config = load_config(str(config_file))

    assert config.llm.provider == "lmstudio"
    assert config.llm.model == "qwen2.5-7b-instruct"
    assert config.llm.base_url == "http://localhost:1234/v1"
    assert config.llm.api_key == "lm-studio"

def test_extraction_engine_lmstudio_init(mock_modules):
    mock_openai, mock_instructor = mock_modules
    mock_client = MagicMock()
    mock_openai.OpenAI.return_value = mock_client

    engine = ExtractionEngine(
        provider="lmstudio",
        model="qwen2.5-7b-instruct",
        base_url="http://custom:5678",
        api_key="custom-key"
    )

    client = engine._get_client()

    mock_openai.OpenAI.assert_called_with(
        base_url="http://custom:5678",
        api_key="custom-key"
    )
    mock_instructor.from_openai.assert_called()

def test_extraction_engine_lmstudio_defaults(mock_modules):
    mock_openai, mock_instructor = mock_modules
    mock_client = MagicMock()
    mock_openai.OpenAI.return_value = mock_client

    engine = ExtractionEngine(
        provider="lmstudio",
        model="qwen2.5-7b-instruct"
    )

    client = engine._get_client()

    mock_openai.OpenAI.assert_called_with(
        base_url="http://localhost:1234/v1",
        api_key="lm-studio"
    )
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_private_llm.py -v`
Expected: 3 new tests FAIL — `ProviderError: Unsupported LLM provider: 'lmstudio'`

**Step 3: Commit failing tests**

```bash
git add tests/test_private_llm.py
git commit -m "test: add failing tests for LM Studio provider"
```

---

### Task 2: Implement LM Studio provider in ExtractionEngine

**Files:**
- Modify: `doc2json/core/extraction/__init__.py`

**Step 1: Add the `lmstudio` branch in `_get_client()`**

In `doc2json/core/extraction/__init__.py`, insert this block after the `elif self.provider == "ollama":` block (after line 280) and before the `elif self.provider == "gemini":` block:

```python
        elif self.provider == "lmstudio":
            # LM Studio is OpenAI-compatible
            try:
                from openai import OpenAI
            except ImportError:
                raise ProviderError(
                    f"openai package not installed (required for lmstudio). "
                    f"Run: pip install doc2json[openai]"
                )

            # Defaults for LM Studio
            base_url = self.base_url or "http://localhost:1234/v1"
            api_key = self.api_key or "lm-studio"

            try:
                self._client = instructor.from_openai(
                    OpenAI(
                        base_url=base_url,
                        api_key=api_key,
                    ),
                    mode=instructor.Mode.TOOLS,
                )
                self._lmstudio_base_url = base_url
                self._lmstudio_api_key = api_key
            except Exception as e:
                raise APIError(
                    f"Failed to initialize LM Studio client: {e}",
                    provider="lmstudio",
                    original_error=e,
                )
```

**Step 2: Update `_fallback_to_json_mode()` to handle LM Studio**

Replace the current `_fallback_to_json_mode` method with:

```python
    def _fallback_to_json_mode(self) -> bool:
        """Fall back to JSON mode if tools aren't supported.

        Works for Ollama and LM Studio providers.

        Returns:
            True if fallback was performed, False otherwise
        """
        if self.provider == "ollama":
            base_url_attr = "_ollama_base_url"
            api_key_attr = "_ollama_api_key"
        elif self.provider == "lmstudio":
            base_url_attr = "_lmstudio_base_url"
            api_key_attr = "_lmstudio_api_key"
        else:
            return False

        if not hasattr(self, base_url_attr):
            return False

        try:
            import instructor
            from openai import OpenAI

            logger.info("Model doesn't support tools, falling back to JSON mode")
            self._client = instructor.from_openai(
                OpenAI(
                    base_url=getattr(self, base_url_attr),
                    api_key=getattr(self, api_key_attr),
                ),
                mode=instructor.Mode.JSON,
            )
            return True
        except Exception:
            return False
```

**Step 3: Update the unsupported provider error message**

In the `else` branch of `_get_client()`, change:

```python
                f"Supported providers: anthropic, openai, gemini, ollama"
```

to:

```python
                f"Supported providers: anthropic, openai, gemini, ollama, lmstudio"
```

**Step 4: Run tests to verify they pass**

Run: `pytest tests/test_private_llm.py -v`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add doc2json/core/extraction/__init__.py
git commit -m "feat: add LM Studio as first-class LLM provider"
```

---

### Task 3: Update documentation

**Files:**
- Modify: `docs/models.md`
- Modify: `doc2json.yml`

**Step 1: Add LM Studio section to `docs/models.md`**

Insert the following after the Ollama section (after the `Sources: [Ollama Structured Outputs]...` line, before the `## Model Selection Guide` heading):

```markdown
---

### LM Studio (Local)

**Best for**: Local inference with a GUI, easy model management, no command line needed

```yaml
llm:
  provider: lmstudio
  model: qwen2.5-7b-instruct  # Whatever model is loaded in LM Studio
```

**Setup**:
1. Download LM Studio from https://lmstudio.ai
2. Load a model in the app
3. Start the local server (toggle in the app, or Developer tab)

The server runs at `http://localhost:1234/v1` by default.

No API key needed. No data leaves your machine.

**Automatic fallback**: Like Ollama, doc2json automatically falls back from TOOLS mode to JSON mode if a model doesn't support function calling.
```

**Step 2: Add LM Studio example to `doc2json.yml`**

Add this commented block after the existing Ollama comment at the end of `doc2json.yml`:

```yaml
# llm:
#   provider: lmstudio
#   model: qwen2.5-7b-instruct
```

**Step 3: Commit**

```bash
git add docs/models.md doc2json.yml
git commit -m "docs: add LM Studio provider documentation and config example"
```

---

### Task 4: Final verification

**Step 1: Run the full test suite**

Run: `pytest -v`
Expected: All tests PASS

**Step 2: Verify unsupported provider error includes lmstudio**

Run: `python -c "from doc2json.core.extraction import ExtractionEngine; e = ExtractionEngine(provider='bad'); e._get_client()"`
Expected: `ProviderError` message includes `lmstudio` in the list
