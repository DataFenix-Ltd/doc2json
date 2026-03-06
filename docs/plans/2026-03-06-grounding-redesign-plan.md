# Grounding Redesign Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Replace chunk-range grounding with LLM-sourced evidence quotes aligned to exact character positions in the source text.

**Architecture:** At extraction time, dynamically wrap the user's Pydantic schema with `_evidence` fields so the LLM returns verbatim source quotes alongside extracted values. After extraction, align those quotes to character positions in the source text using exact + fuzzy matching. Store evidence in JSONL and render it as precise highlights in the review HTML.

**Tech Stack:** Python 3.11+, Pydantic, difflib.SequenceMatcher, instructor

**Design doc:** `docs/plans/2026-03-06-grounding-redesign-design.md`

---

### Task 1: New Data Models (Evidence, FieldGrounding, Grounding)

**Files:**
- Modify: `doc2json/models/result.py:45-59` (replace old FieldGrounding/Grounding)
- Modify: `tests/test_models.py:196-230` (replace old grounding tests)

**Step 1: Write the failing tests**

In `tests/test_models.py`, replace the `TestGrounding` class entirely:

```python
class TestGrounding:
    def test_evidence_defaults(self):
        from doc2json.models.result import Evidence
        e = Evidence(quote="some text")
        assert e.quote == "some text"
        assert e.char_start is None
        assert e.char_end is None
        assert e.alignment == "none"

    def test_evidence_with_alignment(self):
        from doc2json.models.result import Evidence
        e = Evidence(quote="hello", char_start=10, char_end=15, alignment="exact")
        assert e.char_start == 10
        assert e.alignment == "exact"

    def test_field_grounding(self):
        from doc2json.models.result import FieldGrounding, Evidence
        fg = FieldGrounding(evidences=[
            Evidence(quote="a", char_start=0, char_end=1, alignment="exact"),
            Evidence(quote="b", char_start=10, char_end=11, alignment="fuzzy"),
        ])
        assert len(fg.evidences) == 2

    def test_grounding_model(self):
        from doc2json.models.result import Grounding, FieldGrounding, Evidence
        g = Grounding(
            mode="basic",
            fields={
                "title": FieldGrounding(evidences=[
                    Evidence(quote="hello", char_start=0, char_end=5, alignment="exact")
                ]),
            },
        )
        assert g.mode == "basic"
        assert len(g.fields["title"].evidences) == 1

    def test_grounding_in_output_dict(self):
        from doc2json.models.result import ExtractionResult, Grounding, FieldGrounding, Evidence
        grounding = Grounding(
            mode="basic",
            fields={
                "title": FieldGrounding(evidences=[
                    Evidence(quote="hello world", char_start=0, char_end=11, alignment="exact")
                ]),
            },
        )
        result = ExtractionResult(
            source_file="test.pdf",
            schema_name="test",
            schema_version="1",
            data={"title": "Hello"},
            grounding=grounding,
        )
        output = result.to_output_dict()
        assert "_grounding" in output
        assert output["_grounding"]["mode"] == "basic"
        assert output["_grounding"]["fields"]["title"]["evidences"][0]["quote"] == "hello world"
        assert output["_grounding"]["fields"]["title"]["evidences"][0]["alignment"] == "exact"

    def test_no_grounding_omitted(self):
        from doc2json.models.result import ExtractionResult
        result = ExtractionResult(
            source_file="test.pdf",
            schema_name="test",
            schema_version="1",
            data={"title": "Hello"},
        )
        output = result.to_output_dict()
        assert "_grounding" not in output
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_models.py::TestGrounding -v`
Expected: FAIL — `Evidence` class does not exist yet

**Step 3: Update the models**

In `doc2json/models/result.py`, replace lines 45-59 (the old `FieldGrounding` and `Grounding` classes) with:

```python
class Evidence(BaseModel):
    """A verbatim quote from the source text supporting an extracted value."""
    quote: str = Field(description="Verbatim text from the source document")
    char_start: Optional[int] = Field(default=None, description="Start offset in source (filled by alignment)")
    char_end: Optional[int] = Field(default=None, description="End offset in source (filled by alignment)")
    alignment: str = Field(default="none", description="Alignment status: exact, fuzzy, failed, none")


class FieldGrounding(BaseModel):
    """Source evidence for a single field's extracted value."""
    evidences: list[Evidence] = Field(description="Source evidence quotes (1 for basic, up to 5 for full)")


class Grounding(BaseModel):
    """Source grounding metadata for an extraction."""
    mode: str = Field(description="Grounding mode: basic or full")
    fields: dict[str, FieldGrounding] = Field(
        default_factory=dict,
        description="Per-field evidence mapping"
    )
```

Then update `to_output_dict()` in `ExtractionResult` — replace lines 119-133 with:

```python
        # Add grounding if present
        if self.grounding:
            result["_grounding"] = {
                "mode": self.grounding.mode,
                "fields": {
                    name: {
                        "evidences": [
                            {
                                "quote": e.quote,
                                "char_start": e.char_start,
                                "char_end": e.char_end,
                                "alignment": e.alignment,
                            }
                            for e in fg.evidences
                        ],
                    }
                    for name, fg in self.grounding.fields.items()
                },
            }
```

**Step 4: Run tests to verify they pass**

Run: `pytest tests/test_models.py::TestGrounding -v`
Expected: PASS (all 6 tests)

Also run: `pytest tests/test_models.py -v`
Expected: PASS (all existing tests still pass)

**Step 5: Commit**

```bash
git add doc2json/models/result.py tests/test_models.py
git commit -m "feat: replace chunk-range grounding with evidence-based grounding model"
```

---

### Task 2: Grounding Config Option

**Files:**
- Modify: `doc2json/config/loader.py:50-64` (add grounding field to SchemaConfig)
- Modify: `doc2json/config/loader.py:305-327` (parse grounding in _parse_schemas)
- Modify: `tests/test_config.py`

**Step 1: Write the failing tests**

Add to `tests/test_config.py`:

```python
class TestGroundingConfig:
    def test_grounding_default_off(self, tmp_path):
        """Grounding defaults to 'off'."""
        config_file = tmp_path / "doc2json.yml"
        config_file.write_text("schemas:\n  - test\nllm:\n  provider: anthropic\n")
        config = load_config(str(config_file))
        assert config.schemas[0].grounding == "off"

    def test_grounding_basic(self, tmp_path):
        """Grounding can be set to 'basic'."""
        config_file = tmp_path / "doc2json.yml"
        config_file.write_text("schemas:\n  - name: test\n    grounding: basic\nllm:\n  provider: anthropic\n")
        config = load_config(str(config_file))
        assert config.schemas[0].grounding == "basic"

    def test_grounding_full(self, tmp_path):
        """Grounding can be set to 'full'."""
        config_file = tmp_path / "doc2json.yml"
        config_file.write_text("schemas:\n  - name: test\n    grounding: full\nllm:\n  provider: anthropic\n")
        config = load_config(str(config_file))
        assert config.schemas[0].grounding == "full"

    def test_grounding_invalid(self, tmp_path):
        """Invalid grounding value raises ConfigError."""
        config_file = tmp_path / "doc2json.yml"
        config_file.write_text("schemas:\n  - name: test\n    grounding: extreme\nllm:\n  provider: anthropic\n")
        with pytest.raises(ConfigError, match="Invalid grounding"):
            load_config(str(config_file))
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_config.py::TestGroundingConfig -v`
Expected: FAIL — `grounding` attribute does not exist on SchemaConfig

**Step 3: Add grounding to SchemaConfig and parser**

In `doc2json/config/loader.py`, add to `SchemaConfig` (after `max_chars` field, around line 63):

```python
    grounding: str = "off"  # off | basic | full
```

In `_parse_schemas()`, after the `large_doc_strategy` parsing block (around line 314), add:

```python
                # Parse grounding mode
                grounding_str = item.get("grounding", "off")
                if grounding_str not in ("off", "basic", "full"):
                    raise ConfigError(
                        f"Invalid grounding '{grounding_str}' in schemas[{i}]. "
                        f"Valid options: off, basic, full"
                    )
```

And pass `grounding=grounding_str` to the `SchemaConfig()` constructor (around line 326).

**Step 4: Run tests to verify they pass**

Run: `pytest tests/test_config.py::TestGroundingConfig -v`
Expected: PASS (all 4 tests)

Also run: `pytest tests/test_config.py -v`
Expected: PASS (all existing config tests still pass)

**Step 5: Commit**

```bash
git add doc2json/config/loader.py tests/test_config.py
git commit -m "feat: add grounding config option (off/basic/full)"
```

---

### Task 3: Wrapper Schema Builder

This is the core new module. It dynamically wraps a user's Pydantic schema with `_evidence` fields.

**Files:**
- Create: `doc2json/core/grounding.py`
- Create: `tests/test_grounding.py`

**Step 1: Write the failing tests**

Create `tests/test_grounding.py`:

```python
import pytest
from pydantic import BaseModel, Field
from typing import Optional


class SimpleSchema(BaseModel):
    title: str
    summary: str
    count: int


class Subtopic(BaseModel):
    title: str
    content: str


class NestedSchema(BaseModel):
    title: str
    summary: str
    subtopics: list[Subtopic]


class TestBuildGroundedSchemaBasic:
    """Tests for basic mode: one evidence per top-level field."""

    def test_adds_evidence_fields(self):
        from doc2json.core.grounding import build_grounded_schema
        Grounded = build_grounded_schema(SimpleSchema, mode="basic")
        fields = Grounded.model_fields
        assert "title" in fields
        assert "title_evidence" in fields
        assert "summary" in fields
        assert "summary_evidence" in fields
        assert "count" in fields
        assert "count_evidence" in fields

    def test_evidence_fields_are_strings(self):
        from doc2json.core.grounding import build_grounded_schema
        Grounded = build_grounded_schema(SimpleSchema, mode="basic")
        # Evidence fields should accept strings
        instance = Grounded(
            title="ML", title_evidence="Machine learning is",
            summary="A field", summary_evidence="a field of study",
            count=5, count_evidence="five topics",
        )
        assert instance.title_evidence == "Machine learning is"

    def test_nested_schema_basic_mode(self):
        """In basic mode, nested types are NOT wrapped — only top-level fields get evidence."""
        from doc2json.core.grounding import build_grounded_schema
        Grounded = build_grounded_schema(NestedSchema, mode="basic")
        fields = Grounded.model_fields
        assert "subtopics_evidence" in fields
        # The subtopics list items should NOT have evidence fields
        instance = Grounded(
            title="ML", title_evidence="quote",
            summary="A field", summary_evidence="quote",
            subtopics=[{"title": "History", "content": "text"}],
            subtopics_evidence="History of ML",
        )
        assert isinstance(instance.subtopics[0], Subtopic)


class TestBuildGroundedSchemaFull:
    """Tests for full mode: evidence per leaf in nested types."""

    def test_nested_types_get_evidence(self):
        from doc2json.core.grounding import build_grounded_schema
        Grounded = build_grounded_schema(NestedSchema, mode="full")
        # Create instance — subtopic items should have evidence fields
        instance = Grounded(
            title="ML", title_evidence="quote",
            summary="A field", summary_evidence="quote",
            subtopics=[{
                "title": "History", "title_evidence": "History of ML",
                "content": "text", "content_evidence": "some content",
            }],
        )
        # Subtopic items should have evidence fields
        sub = instance.subtopics[0]
        assert hasattr(sub, "title_evidence")
        assert sub.title_evidence == "History of ML"

    def test_simple_schema_same_as_basic(self):
        """For schemas with no nested types, full behaves like basic."""
        from doc2json.core.grounding import build_grounded_schema
        BasicGrounded = build_grounded_schema(SimpleSchema, mode="basic")
        FullGrounded = build_grounded_schema(SimpleSchema, mode="full")
        assert set(BasicGrounded.model_fields.keys()) == set(FullGrounded.model_fields.keys())


class TestExtractEvidences:
    """Tests for stripping evidence from grounded extraction result."""

    def test_strips_evidence_fields(self):
        from doc2json.core.grounding import build_grounded_schema, extract_evidences
        Grounded = build_grounded_schema(SimpleSchema, mode="basic")
        instance = Grounded(
            title="ML", title_evidence="Machine learning",
            summary="A field", summary_evidence="a field of study",
            count=5, count_evidence="five topics",
        )
        clean_data, evidences = extract_evidences(instance, mode="basic")
        assert clean_data == {"title": "ML", "summary": "A field", "count": 5}
        assert evidences["title"] == ["Machine learning"]
        assert evidences["summary"] == ["a field of study"]
        assert evidences["count"] == ["five topics"]

    def test_strips_nested_evidence_full_mode(self):
        from doc2json.core.grounding import build_grounded_schema, extract_evidences
        Grounded = build_grounded_schema(NestedSchema, mode="full")
        instance = Grounded(
            title="ML", title_evidence="quote1",
            summary="A field", summary_evidence="quote2",
            subtopics=[{
                "title": "History", "title_evidence": "History of ML",
                "content": "text", "content_evidence": "some text",
            }],
        )
        clean_data, evidences = extract_evidences(instance, mode="full")
        assert "title_evidence" not in clean_data
        assert clean_data["subtopics"][0] == {"title": "History", "content": "text"}
        assert evidences["subtopics.0.title"] == ["History of ML"]
        assert evidences["subtopics.0.content"] == ["some text"]
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_grounding.py -v`
Expected: FAIL — module `doc2json.core.grounding` does not exist

**Step 3: Implement the grounding module**

Create `doc2json/core/grounding.py`:

```python
"""Dynamic schema wrapping for LLM-sourced evidence grounding."""

from typing import Any, Type, get_args, get_origin
from pydantic import BaseModel, Field, create_model


# Maximum evidence quotes per field in full mode
MAX_EVIDENCES_PER_FIELD = 5

EVIDENCE_DESCRIPTION = "Verbatim quote from the source text (under 200 chars). Copy exactly, do not paraphrase."


def build_grounded_schema(
    schema: Type[BaseModel], mode: str = "basic"
) -> Type[BaseModel]:
    """Build a wrapper schema that adds _evidence fields alongside each data field.

    Args:
        schema: The user's Pydantic schema class
        mode: "basic" (one evidence per top-level field) or
              "full" (evidence per leaf in nested types)

    Returns:
        A new Pydantic model class with evidence fields interleaved
    """
    fields = {}

    for name, field_info in schema.model_fields.items():
        annotation = field_info.annotation

        if mode == "full" and _is_list_of_basemodel(annotation):
            # Wrap the inner model too
            inner_model = _get_list_inner_model(annotation)
            grounded_inner = build_grounded_schema(inner_model, mode="full")
            fields[name] = (list[grounded_inner], field_info)
        else:
            # Keep original field as-is
            fields[name] = (annotation, field_info)
            # Add evidence field right after
            fields[f"{name}_evidence"] = (
                str,
                Field(description=EVIDENCE_DESCRIPTION),
            )

    return create_model(
        f"Grounded{schema.__name__}",
        **fields,
    )


def extract_evidences(
    grounded_instance: BaseModel, mode: str = "basic"
) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """Strip evidence fields from a grounded extraction, returning clean data and evidences.

    Args:
        grounded_instance: Instance of the grounded wrapper schema
        mode: "basic" or "full"

    Returns:
        Tuple of (clean_data_dict, evidences_dict)
        - clean_data_dict: The extraction data without evidence fields
        - evidences_dict: Mapping of field_name -> list of evidence quotes
          For nested fields in full mode, keys use dot notation: "subtopics.0.title"
    """
    data = grounded_instance.model_dump(mode="json")
    clean = {}
    evidences = {}

    for key, value in data.items():
        if key.endswith("_evidence"):
            field_name = key[: -len("_evidence")]
            evidences[field_name] = [value] if value else []
        elif isinstance(value, list) and mode == "full":
            # Check if list items have evidence fields
            clean_items = []
            for i, item in enumerate(value):
                if isinstance(item, dict):
                    clean_item = {}
                    for k, v in item.items():
                        if k.endswith("_evidence"):
                            fname = k[: -len("_evidence")]
                            evidences[f"{key}.{i}.{fname}"] = [v] if v else []
                        else:
                            clean_item[k] = v
                    clean_items.append(clean_item)
                else:
                    clean_items.append(item)
            clean[key] = clean_items
        else:
            clean[key] = value

    return clean, evidences


def _is_list_of_basemodel(annotation: Any) -> bool:
    """Check if annotation is list[SomeBaseModel]."""
    origin = get_origin(annotation)
    if origin is not list:
        return False
    args = get_args(annotation)
    if not args:
        return False
    try:
        return isinstance(args[0], type) and issubclass(args[0], BaseModel)
    except TypeError:
        return False


def _get_list_inner_model(annotation: Any) -> Type[BaseModel]:
    """Get the BaseModel type from list[SomeBaseModel]."""
    return get_args(annotation)[0]
```

**Step 4: Run tests to verify they pass**

Run: `pytest tests/test_grounding.py -v`
Expected: PASS (all 7 tests)

**Step 5: Commit**

```bash
git add doc2json/core/grounding.py tests/test_grounding.py
git commit -m "feat: add grounding module with wrapper schema builder"
```

---

### Task 4: Evidence Alignment

**Files:**
- Modify: `doc2json/core/grounding.py` (add `align_evidences` function)
- Modify: `tests/test_grounding.py` (add alignment tests)

**Step 1: Write the failing tests**

Add to `tests/test_grounding.py`:

```python
class TestAlignEvidences:
    """Tests for aligning evidence quotes to source text positions."""

    def test_exact_match(self):
        from doc2json.core.grounding import align_evidences
        from doc2json.models.result import Evidence
        source = "Machine learning is a field of study in artificial intelligence."
        evidences = {"title": ["Machine learning is a field"]}
        result = align_evidences(evidences, source)
        assert len(result["title"]) == 1
        e = result["title"][0]
        assert e.alignment == "exact"
        assert e.char_start == 0
        assert e.char_end == 27
        assert source[e.char_start:e.char_end] == "Machine learning is a field"

    def test_fuzzy_match(self):
        from doc2json.core.grounding import align_evidences
        source = "Machine learning is a field of study in artificial intelligence."
        # Slightly different from source (extra comma)
        evidences = {"title": ["Machine learning, is a field"]}
        result = align_evidences(evidences, source)
        e = result["title"][0]
        assert e.alignment == "fuzzy"
        assert e.char_start is not None

    def test_no_match(self):
        from doc2json.core.grounding import align_evidences
        source = "Machine learning is a field of study."
        evidences = {"title": ["Quantum computing and physics"]}
        result = align_evidences(evidences, source)
        e = result["title"][0]
        assert e.alignment == "failed"
        assert e.char_start is None

    def test_multiple_evidences(self):
        from doc2json.core.grounding import align_evidences
        source = "Alpha is first. Beta is second. Gamma is third."
        evidences = {
            "items": ["Alpha is first", "Beta is second"],
        }
        result = align_evidences(evidences, source)
        assert len(result["items"]) == 2
        assert result["items"][0].char_start == 0
        assert result["items"][1].char_start == 16

    def test_empty_quote(self):
        from doc2json.core.grounding import align_evidences
        source = "Some text"
        evidences = {"title": []}
        result = align_evidences(evidences, source)
        assert result["title"] == []
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_grounding.py::TestAlignEvidences -v`
Expected: FAIL — `align_evidences` does not exist

**Step 3: Implement alignment**

Add to `doc2json/core/grounding.py`:

```python
import difflib

from doc2json.models.result import Evidence, FieldGrounding

# Minimum similarity ratio for fuzzy matching
FUZZY_THRESHOLD = 0.6


def align_evidences(
    evidences: dict[str, list[str]],
    source_text: str,
) -> dict[str, list[Evidence]]:
    """Align evidence quotes to character positions in the source text.

    For each evidence quote:
    1. Try exact substring match (fast path)
    2. Fall back to fuzzy matching with difflib.SequenceMatcher
    3. If below threshold, mark as "failed"

    Args:
        evidences: Mapping of field_name -> list of quote strings
        source_text: The original document text

    Returns:
        Mapping of field_name -> list of Evidence with alignment info
    """
    result = {}

    for field_name, quotes in evidences.items():
        aligned = []
        for quote in quotes:
            if not quote:
                continue
            evidence = _align_single(quote, source_text)
            aligned.append(evidence)
        result[field_name] = aligned

    return result


def _align_single(quote: str, source_text: str) -> Evidence:
    """Align a single quote to the source text."""
    # Try exact match first
    idx = source_text.find(quote)
    if idx >= 0:
        return Evidence(
            quote=quote,
            char_start=idx,
            char_end=idx + len(quote),
            alignment="exact",
        )

    # Fuzzy match: slide a window over source text
    quote_len = len(quote)
    if quote_len == 0 or len(source_text) == 0:
        return Evidence(quote=quote, alignment="failed")

    best_ratio = 0.0
    best_start = 0
    best_end = 0

    # Use a window slightly larger than the quote to allow for length differences
    window_min = max(1, int(quote_len * 0.7))
    window_max = min(len(source_text), int(quote_len * 1.5))
    step = max(1, quote_len // 10)  # Step size for sliding window

    for window_size in (quote_len, window_min, window_max):
        for start in range(0, len(source_text) - window_size + 1, step):
            end = start + window_size
            candidate = source_text[start:end]
            ratio = difflib.SequenceMatcher(None, quote, candidate).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_start = start
                best_end = end

    if best_ratio >= FUZZY_THRESHOLD:
        return Evidence(
            quote=quote,
            char_start=best_start,
            char_end=best_end,
            alignment="fuzzy",
        )

    return Evidence(quote=quote, alignment="failed")


def build_grounding(
    evidences: dict[str, list[str]],
    source_text: str,
    mode: str,
) -> "Grounding":
    """Build a complete Grounding object from raw evidences and source text.

    Args:
        evidences: Mapping of field_name -> list of quote strings
        source_text: The original document text
        mode: "basic" or "full"

    Returns:
        Grounding model instance
    """
    from doc2json.models.result import Grounding

    aligned = align_evidences(evidences, source_text)
    fields = {}
    for field_name, evidence_list in aligned.items():
        if evidence_list:
            fields[field_name] = FieldGrounding(evidences=evidence_list)

    return Grounding(mode=mode, fields=fields)
```

**Step 4: Run tests to verify they pass**

Run: `pytest tests/test_grounding.py::TestAlignEvidences -v`
Expected: PASS (all 5 tests)

Run full suite: `pytest tests/test_grounding.py -v`
Expected: PASS (all 12 tests)

**Step 5: Commit**

```bash
git add doc2json/core/grounding.py tests/test_grounding.py
git commit -m "feat: add evidence alignment with exact + fuzzy matching"
```

---

### Task 5: Update Extraction Prompt and Integrate Grounding into Engine

**Files:**
- Modify: `doc2json/core/extraction/__init__.py:500-523` (update prompt)
- Modify: `doc2json/core/engine.py:147-212` (replace chunk grounding with evidence grounding)
- Modify: `doc2json/cli/main.py` (add warning for full grounding)

**Step 1: Write a test for the new prompt**

Add to `tests/test_extraction.py` (or create new test file if preferred):

```python
class TestExtractionPrompt:
    def test_base_prompt_includes_explicit_instruction(self):
        from doc2json.core.extraction import _build_extraction_prompt
        prompt = _build_extraction_prompt("some document text", grounding=False)
        assert "explicitly stated" in prompt
        assert "use null" in prompt.lower() or "null" in prompt

    def test_grounding_prompt_includes_evidence_instruction(self):
        from doc2json.core.extraction import _build_extraction_prompt
        prompt = _build_extraction_prompt("some document text", grounding=True)
        assert "verbatim" in prompt.lower()
        assert "200 characters" in prompt or "200 chars" in prompt
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_extraction.py::TestExtractionPrompt -v`
Expected: FAIL — `_build_extraction_prompt` does not exist

**Step 3: Implement prompt builder and integrate grounding**

In `doc2json/core/extraction/__init__.py`, add a new function before the `ExtractionEngine` class:

```python
def _build_extraction_prompt(text: str, grounding: bool = False) -> str:
    """Build the extraction prompt with optional grounding instructions.

    Args:
        text: The document text to extract from
        grounding: Whether to include evidence instructions

    Returns:
        Complete prompt string
    """
    prompt = (
        "Extract structured data from the following document according to the schema provided.\n"
        "Only include information that is explicitly stated in the document.\n"
        "If a field cannot be determined from the text, use null.\n"
    )

    if grounding:
        prompt += (
            "\nFor each _evidence field, copy a verbatim quote from the document that supports your extracted value.\n"
            "Keep quotes under 200 characters. Do not paraphrase — use the exact text from the document.\n"
        )

    prompt += f"\nDocument:\n{text}"
    return prompt
```

Then update `extract_with_metadata()` to use this prompt builder. Replace the prompt string in `_do_extract()` (line ~508):

```python
        def _do_extract():
            prompt = _build_extraction_prompt(text, grounding=False)
            if self.provider == "anthropic":
                return client.messages.create_with_completion(
                    model=self.model,
                    max_tokens=4096,
                    messages=[{"role": "user", "content": prompt}],
                    response_model=schema,
                )
            else:
                return client.chat.completions.create_with_completion(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    response_model=schema,
                )
```

Add a new method `extract_grounded()` to `ExtractionEngine`:

```python
    def extract_grounded(
        self, text: str, schema: Type[BaseModel], mode: str = "basic"
    ) -> ExtractionResponse:
        """Extract structured data with evidence grounding.

        Wraps the schema with evidence fields, extracts, then separates
        clean data from evidence quotes.

        Args:
            text: The document text to extract from
            schema: Pydantic model class defining the extraction schema
            mode: "basic" or "full"

        Returns:
            ExtractionResponse where data is the grounded wrapper instance
        """
        from doc2json.core.grounding import build_grounded_schema

        grounded_schema = build_grounded_schema(schema, mode=mode)
        client = self._get_client()

        def _do_extract():
            prompt = _build_extraction_prompt(text, grounding=True)
            if self.provider == "anthropic":
                return client.messages.create_with_completion(
                    model=self.model,
                    max_tokens=4096,
                    messages=[{"role": "user", "content": prompt}],
                    response_model=grounded_schema,
                )
            else:
                return client.chat.completions.create_with_completion(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    response_model=grounded_schema,
                )

        result = self._call_with_retry(_do_extract)

        if isinstance(result, tuple) and len(result) == 2:
            data, completion = result
            tokens = _extract_token_usage(completion)
            return ExtractionResponse(data=data, tokens=tokens)

        return ExtractionResponse(data=result, tokens=None)
```

Now update `doc2json/core/engine.py`. In `_run_extraction()`, replace the old grounding logic (lines 147-212) with:

```python
                    grounding = None
                    if chunks:
                        # Chunked extraction: extract each chunk, then merge
                        partials = []
                        chunk_tokens = TokenUsage(input_tokens=0, output_tokens=0)
                        context_tail = ""

                        for chunk in chunks:
                            if context_tail:
                                chunk_prompt = (
                                    "[Previous context — do not extract from this section]\n"
                                    f"{context_tail}\n\n"
                                    "[Document text — extract from this section]\n"
                                    f"{chunk.text}"
                                )
                            else:
                                chunk_prompt = chunk.text

                            chunk_response = engine.extract_with_metadata(
                                chunk_prompt, schema_class
                            )
                            partials.append(chunk_response.data)
                            if chunk_response.tokens:
                                chunk_tokens = TokenUsage(
                                    input_tokens=chunk_tokens.input_tokens + chunk_response.tokens.input_tokens,
                                    output_tokens=chunk_tokens.output_tokens + chunk_response.tokens.output_tokens,
                                )

                            context_tail = chunk.text[-500:] if len(chunk.text) > 500 else chunk.text

                        merge_response = engine.merge_extractions(partials, schema_class)
                        extracted = merge_response.data
                        if merge_response.tokens:
                            chunk_tokens = TokenUsage(
                                input_tokens=chunk_tokens.input_tokens + merge_response.tokens.input_tokens,
                                output_tokens=chunk_tokens.output_tokens + merge_response.tokens.output_tokens,
                            )
                        extract_tokens = chunk_tokens

                    elif schema_config.grounding != "off":
                        # Grounded single-pass extraction
                        from doc2json.core.grounding import extract_evidences, build_grounding

                        grounded_response = engine.extract_grounded(
                            text, schema_class, mode=schema_config.grounding
                        )
                        clean_data, evidences = extract_evidences(
                            grounded_response.data, mode=schema_config.grounding
                        )
                        grounding = build_grounding(
                            evidences, text, mode=schema_config.grounding
                        )

                        # Reconstruct extracted as a schema instance from clean data
                        extracted = schema_class(**clean_data)
                        extract_tokens = grounded_response.tokens

                    else:
                        # Standard single-pass extraction (no grounding)
                        extract_response = engine.extract_with_metadata(text, schema_class)
                        extracted = extract_response.data
                        extract_tokens = extract_response.tokens
```

In `doc2json/cli/main.py`, in the `extract` command, add after schema loading (before processing starts):

```python
        if schema_config.grounding == "full":
            click.echo("Warning: Full grounding enabled — this increases token usage significantly.")
```

**Step 4: Run tests to verify they pass**

Run: `pytest tests/test_extraction.py::TestExtractionPrompt -v`
Expected: PASS

Run: `pytest tests/ -v --ignore=tests/test_schema_design.py`
Expected: PASS (ignore pre-existing failures)

**Step 5: Commit**

```bash
git add doc2json/core/extraction/__init__.py doc2json/core/engine.py doc2json/cli/main.py tests/test_extraction.py
git commit -m "feat: integrate evidence grounding into extraction pipeline"
```

---

### Task 6: Update Visualization for Evidence-Based Highlighting

**Files:**
- Modify: `doc2json/core/visualization.py:130-172` (replace `_highlight_source`)
- Modify: `doc2json/core/visualization.py:175-210` (update `_render_fields`)
- Modify: `tests/test_visualization.py` (update tests for new grounding format)

**Step 1: Write the failing tests**

Replace `tests/test_visualization.py` entirely:

```python
import pytest
from doc2json.core.visualization import generate_review_html


class TestGenerateReviewHtml:
    def test_basic_html_generation(self):
        records = [
            {
                "_source_file": "test.pdf",
                "_schema": "invoice",
                "title": "Invoice #1",
                "total": 100.0,
            }
        ]
        source_texts = {"test.pdf": "This is the invoice text with title Invoice #1 and total 100.0"}
        html = generate_review_html(records, source_texts, schema_name="invoice")
        assert "<html" in html
        assert "Invoice #1" in html
        assert "test.pdf" in html

    def test_html_with_evidence_grounding(self):
        """Evidence-based grounding highlights specific spans."""
        records = [
            {
                "_source_file": "test.pdf",
                "_schema": "invoice",
                "title": "Hello",
                "_grounding": {
                    "mode": "basic",
                    "fields": {
                        "title": {
                            "evidences": [{
                                "quote": "Hello world",
                                "char_start": 0,
                                "char_end": 11,
                                "alignment": "exact",
                            }],
                        },
                    },
                },
            }
        ]
        source_texts = {"test.pdf": "Hello world this is a test document."}
        html = generate_review_html(records, source_texts, schema_name="invoice")
        assert 'class="grounded"' in html
        # Should highlight only "Hello world", not the whole text
        assert "Hello world" in html

    def test_html_with_no_grounding(self):
        records = [
            {
                "_source_file": "test.pdf",
                "_schema": "invoice",
                "title": "Hello",
            }
        ]
        source_texts = {"test.pdf": "Hello world"}
        html = generate_review_html(records, source_texts, schema_name="invoice")
        assert "<html" in html
        assert "Hello" in html

    def test_html_with_failed_alignment(self):
        """Failed alignment shows evidence quote but no highlight."""
        records = [
            {
                "_source_file": "test.pdf",
                "_schema": "test",
                "title": "Something",
                "_grounding": {
                    "mode": "basic",
                    "fields": {
                        "title": {
                            "evidences": [{
                                "quote": "not in source",
                                "char_start": None,
                                "char_end": None,
                                "alignment": "failed",
                            }],
                        },
                    },
                },
            }
        ]
        source_texts = {"test.pdf": "Totally different text"}
        html = generate_review_html(records, source_texts, schema_name="test")
        # Should still show the quote in the fields panel
        assert "not in source" in html

    def test_html_self_contained(self):
        records = [{"_source_file": "a.pdf", "_schema": "t", "x": 1}]
        source_texts = {"a.pdf": "text"}
        html = generate_review_html(records, source_texts, schema_name="t")
        assert "<style>" in html

    def test_multiple_evidences(self):
        """Multiple evidence spans for one field are all highlighted."""
        records = [
            {
                "_source_file": "test.pdf",
                "_schema": "test",
                "items": ["Alpha", "Beta"],
                "_grounding": {
                    "mode": "full",
                    "fields": {
                        "items": {
                            "evidences": [
                                {"quote": "Alpha is first", "char_start": 0, "char_end": 14, "alignment": "exact"},
                                {"quote": "Beta is second", "char_start": 16, "char_end": 30, "alignment": "exact"},
                            ],
                        },
                    },
                },
            }
        ]
        source_texts = {"test.pdf": "Alpha is first. Beta is second. Done."}
        html = generate_review_html(records, source_texts, schema_name="test")
        assert html.count('class="grounded"') == 2
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_visualization.py -v`
Expected: FAIL — old grounding format tests break / new tests expect new behavior

**Step 3: Update visualization module**

Rewrite `_highlight_source` and `_render_fields` in `doc2json/core/visualization.py`:

Replace `_highlight_source` (lines 130-172):

```python
def _highlight_source(
    text: str, grounding: dict | None, data_fields: dict
) -> str:
    """Apply color highlights to source text based on evidence grounding data."""
    if not grounding or not text:
        return html.escape(text)

    fields_info = grounding.get("fields", {})
    if not fields_info:
        return html.escape(text)

    # Collect all evidence spans with their field info
    intervals = []
    field_names = sorted(fields_info.keys())
    for idx, field_name in enumerate(field_names):
        info = fields_info[field_name]
        for evidence in info.get("evidences", []):
            char_start = evidence.get("char_start")
            char_end = evidence.get("char_end")
            if char_start is not None and char_end is not None:
                intervals.append((
                    char_start,
                    char_end,
                    field_name,
                    idx % len(FIELD_COLORS),
                ))

    if not intervals:
        return html.escape(text)

    intervals.sort(key=lambda x: x[0])

    result = []
    pos = 0
    for char_start, char_end, field_name, color_idx in intervals:
        start = max(char_start, pos)
        if start > pos:
            result.append(html.escape(text[pos:start]))
        if start < char_end:
            color = FIELD_COLORS[color_idx]
            highlighted = html.escape(text[start:char_end])
            result.append(
                f'<span class="grounded" style="background:{color}33;border-bottom:2px solid {color}" '
                f'title="{html.escape(field_name)}">{highlighted}</span>'
            )
        pos = max(pos, char_end)

    if pos < len(text):
        result.append(html.escape(text[pos:]))

    return "".join(result)
```

Replace `_render_fields` (lines 175-210):

```python
def _render_fields(data_fields: dict, grounding: dict | None) -> str:
    """Render extracted fields as HTML rows."""
    fields_info = grounding.get("fields", {}) if grounding else {}
    field_names = sorted(fields_info.keys()) if fields_info else []

    rows = []
    for name, value in data_fields.items():
        if isinstance(value, (list, dict)):
            value_str = html.escape(json.dumps(value, indent=2))
            value_html = f"<pre>{value_str}</pre>"
        else:
            value_html = html.escape(str(value)) if value is not None else "<em>null</em>"

        source_html = ""
        if name in fields_info:
            info = fields_info[name]
            evidences = info.get("evidences", [])
            color_idx = field_names.index(name) if name in field_names else 0
            color = FIELD_COLORS[color_idx % len(FIELD_COLORS)]

            evidence_parts = []
            for e in evidences:
                quote = html.escape(e.get("quote", ""))
                alignment = e.get("alignment", "none")
                if alignment == "failed":
                    evidence_parts.append(
                        f'<div class="evidence-quote evidence-failed">'
                        f'"{quote}" <em>(could not locate in source)</em></div>'
                    )
                else:
                    char_start = e.get("char_start", 0)
                    char_end = e.get("char_end", 0)
                    evidence_parts.append(
                        f'<div class="evidence-quote">'
                        f'<span class="color-dot" style="background:{color}"></span>'
                        f'"{quote}" '
                        f'<span class="evidence-pos">(chars {char_start:,}\u2013{char_end:,}, {alignment})</span>'
                        f'</div>'
                    )

            if evidence_parts:
                source_html = f'<div class="field-source">{"".join(evidence_parts)}</div>'

        rows.append(
            f'<div class="field-row">'
            f'<div class="field-name">{html.escape(name)}</div>'
            f'<div class="field-value">{value_html}</div>'
            f'{source_html}'
            f'</div>'
        )

    return "".join(rows)
```

Also add these CSS rules to the `<style>` block in `generate_review_html`:

```css
    .evidence-quote {{ font-size: 0.75rem; color: #64748b; margin-top: 0.25rem; font-style: italic; }}
    .evidence-failed {{ color: #dc2626; }}
    .evidence-pos {{ font-size: 0.65rem; color: #94a3b8; }}
```

**Step 4: Run tests to verify they pass**

Run: `pytest tests/test_visualization.py -v`
Expected: PASS (all 6 tests)

**Step 5: Commit**

```bash
git add doc2json/core/visualization.py tests/test_visualization.py
git commit -m "feat: update visualization for evidence-based grounding highlights"
```

---

### Task 7: Clean Up Old Grounding References

**Files:**
- Modify: `doc2json/core/engine.py` — remove old `from doc2json.models.result import Grounding, FieldGrounding` import inside the chunks block
- Modify: `doc2json/config/writer.py` — no changes needed
- Verify: `pytest tests/ -v --ignore=tests/test_schema_design.py` — full suite passes

**Step 1: Search for remaining old grounding references**

Run: `grep -rn "chunks_used\|chunk_tracking\|FieldGrounding.*chunks" doc2json/`

Remove any remaining references to the old chunk-based grounding pattern (the import of `Grounding, FieldGrounding` inside the `if chunks:` block in engine.py should be removed since grounding is now handled separately).

**Step 2: Run full test suite**

Run: `pytest tests/ -v --ignore=tests/test_schema_design.py`
Expected: PASS — all tests pass

**Step 3: Commit**

```bash
git add -u
git commit -m "refactor: remove old chunk-range grounding references"
```
