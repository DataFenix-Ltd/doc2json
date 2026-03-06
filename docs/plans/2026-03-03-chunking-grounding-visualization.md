# Smart Chunking, Source Grounding & HTML Visualization Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add smart document chunking with LLM merge, field-level source grounding, and an HTML review command so large documents are fully extracted without data loss.

**Architecture:** A new `large_doc_strategy: chunk` splits oversized documents at paragraph/sentence boundaries, extracts each chunk independently (with cross-chunk context), then merges via an LLM call. Grounding metadata tracks which chunk each field came from. An HTML visualization command renders extractions with highlighted source regions.

**Tech Stack:** Python, Click (CLI), Pydantic, instructor (LLM structured output). No new dependencies.

---

### Task 1: Add `CHUNK` to `LargeDocStrategy` enum

**Files:**
- Modify: `doc2json/config/loader.py`
- Test: `tests/test_config.py`

**Step 1: Write failing test**

Add to the end of `tests/test_config.py`:

```python
class TestChunkStrategy:
    def test_chunk_strategy_in_config(self, tmp_path):
        config_yaml = """
schemas:
  - name: test
    large_doc_strategy: chunk

llm:
  provider: anthropic
"""
        config_file = tmp_path / "doc2json.yml"
        config_file.write_text(config_yaml)
        config = load_config(str(config_file))
        assert config.schemas[0].large_doc_strategy.value == "chunk"

    def test_chunk_strategy_enum_value(self):
        from doc2json.config.loader import LargeDocStrategy
        assert LargeDocStrategy.CHUNK == "chunk"
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_config.py::TestChunkStrategy -v`
Expected: FAIL — `ValueError: 'chunk' is not a valid LargeDocStrategy`

**Step 3: Add CHUNK to the enum**

In `doc2json/config/loader.py`, add to the `LargeDocStrategy` enum (after `FAIL = "fail"`):

```python
    CHUNK = "chunk"        # Split into chunks, extract each, merge with LLM
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_config.py::TestChunkStrategy -v`
Expected: PASS

**Step 5: Commit**

```bash
git add doc2json/config/loader.py tests/test_config.py
git commit -m "feat: add chunk strategy to LargeDocStrategy enum"
```

---

### Task 2: Implement text chunking module

**Files:**
- Create: `doc2json/core/chunking.py`
- Create: `tests/test_chunking.py`

**Step 1: Write failing tests**

Create `tests/test_chunking.py`:

```python
import pytest
from doc2json.core.chunking import TextChunk, chunk_text


class TestChunkText:
    def test_small_text_single_chunk(self):
        """Text under max_chars returns a single chunk."""
        text = "Hello world."
        chunks = chunk_text(text, max_chars=1000)
        assert len(chunks) == 1
        assert chunks[0].text == text
        assert chunks[0].index == 0
        assert chunks[0].char_start == 0
        assert chunks[0].char_end == len(text)

    def test_splits_at_paragraph_boundaries(self):
        """Text is split at double-newline paragraph boundaries."""
        para1 = "First paragraph. " * 20  # ~340 chars
        para2 = "Second paragraph. " * 20
        para3 = "Third paragraph. " * 20
        text = f"{para1}\n\n{para2}\n\n{para3}"
        chunks = chunk_text(text, max_chars=400)
        assert len(chunks) >= 2
        # Each chunk should be <= max_chars
        for chunk in chunks:
            assert len(chunk.text) <= 400

    def test_chunk_offsets_cover_full_text(self):
        """Chunk char_start/char_end ranges cover the entire original text."""
        text = "Para one.\n\nPara two.\n\nPara three."
        chunks = chunk_text(text, max_chars=15)
        assert chunks[0].char_start == 0
        assert chunks[-1].char_end == len(text)
        # No gaps between chunks
        for i in range(1, len(chunks)):
            assert chunks[i].char_start == chunks[i - 1].char_end

    def test_long_paragraph_falls_back_to_sentences(self):
        """A single paragraph longer than max_chars is split at sentence boundaries."""
        text = "Sentence one. Sentence two. Sentence three. Sentence four. Sentence five."
        chunks = chunk_text(text, max_chars=30)
        assert len(chunks) >= 2
        for chunk in chunks:
            assert len(chunk.text) <= 30 or "." in chunk.text  # may exceed slightly at sentence boundary

    def test_chunk_indices_sequential(self):
        """Chunk indices are 0-based and sequential."""
        text = "A.\n\nB.\n\nC.\n\nD."
        chunks = chunk_text(text, max_chars=5)
        for i, chunk in enumerate(chunks):
            assert chunk.index == i

    def test_empty_text(self):
        """Empty text returns a single empty chunk."""
        chunks = chunk_text("", max_chars=1000)
        assert len(chunks) == 1
        assert chunks[0].text == ""
```

**Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_chunking.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'doc2json.core.chunking'`

**Step 3: Implement chunking module**

Create `doc2json/core/chunking.py`:

```python
"""Smart text chunking that respects paragraph and sentence boundaries."""

import re
from dataclasses import dataclass


@dataclass
class TextChunk:
    """A chunk of text with its position in the original document."""
    text: str
    index: int          # 0-based chunk number
    char_start: int     # start offset in original document
    char_end: int       # end offset in original document


def chunk_text(text: str, max_chars: int) -> list[TextChunk]:
    """Split text into chunks at paragraph boundaries, each <= max_chars.

    Algorithm:
    1. Split at double newlines (paragraphs)
    2. Greedily pack paragraphs into chunks up to max_chars
    3. If a single paragraph exceeds max_chars, split at sentence boundaries
    4. If a single sentence exceeds max_chars, hard-split

    Args:
        text: The full document text
        max_chars: Maximum characters per chunk

    Returns:
        List of TextChunks with sequential indices and non-overlapping char ranges
    """
    if not text or len(text) <= max_chars:
        return [TextChunk(text=text, index=0, char_start=0, char_end=len(text))]

    # Split into paragraphs (preserving the separator positions)
    segments = _split_paragraphs(text)

    # If any segment is too large, split it further at sentence boundaries
    fine_segments = []
    for seg_text, seg_start in segments:
        if len(seg_text) <= max_chars:
            fine_segments.append((seg_text, seg_start))
        else:
            fine_segments.extend(_split_sentences(seg_text, seg_start, max_chars))

    # Greedily pack segments into chunks
    chunks = []
    current_texts = []
    current_start = fine_segments[0][1] if fine_segments else 0
    current_len = 0

    for seg_text, seg_start in fine_segments:
        if current_len + len(seg_text) > max_chars and current_texts:
            # Finalize current chunk
            chunk_text_joined = "".join(current_texts)
            chunks.append(TextChunk(
                text=chunk_text_joined,
                index=len(chunks),
                char_start=current_start,
                char_end=current_start + len(chunk_text_joined),
            ))
            current_texts = []
            current_start = seg_start
            current_len = 0

        current_texts.append(seg_text)
        current_len += len(seg_text)

    # Don't forget the last chunk
    if current_texts:
        chunk_text_joined = "".join(current_texts)
        chunks.append(TextChunk(
            text=chunk_text_joined,
            index=len(chunks),
            char_start=current_start,
            char_end=current_start + len(chunk_text_joined),
        ))

    return chunks


def _split_paragraphs(text: str) -> list[tuple[str, int]]:
    """Split text at double-newline boundaries, returning (text, start_offset) pairs.

    Keeps the separators attached to the end of each segment so no characters are lost.
    """
    parts = re.split(r'(\n\n+)', text)
    segments = []
    offset = 0
    for i, part in enumerate(parts):
        if part:  # skip empty strings from split
            # Attach separator to previous segment
            if i > 0 and re.match(r'\n\n+', part):
                if segments:
                    prev_text, prev_start = segments[-1]
                    segments[-1] = (prev_text + part, prev_start)
                else:
                    segments.append((part, offset))
            else:
                segments.append((part, offset))
        offset += len(part)
    return segments if segments else [("", 0)]


def _split_sentences(text: str, start_offset: int, max_chars: int) -> list[tuple[str, int]]:
    """Split a long paragraph at sentence boundaries.

    Falls back to hard-splitting if a single sentence exceeds max_chars.
    """
    # Split at sentence endings (. ! ?) followed by space or end
    parts = re.split(r'(?<=[.!?])\s+', text)
    segments = []
    offset = start_offset
    for part in parts:
        if len(part) > max_chars:
            # Hard-split long sentences
            for i in range(0, len(part), max_chars):
                piece = part[i:i + max_chars]
                segments.append((piece, offset + i))
            offset += len(part)
        else:
            segments.append((part, offset))
            offset += len(part)
        # Account for the space that was removed by split
        if offset < start_offset + len(text):
            offset += 1  # the space after sentence-ending punctuation

    return segments
```

**Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_chunking.py -v`
Expected: All PASS

**Step 5: Commit**

```bash
git add doc2json/core/chunking.py tests/test_chunking.py
git commit -m "feat: add smart text chunking module"
```

---

### Task 3: Add `merge_extractions` to ExtractionEngine

**Files:**
- Modify: `doc2json/core/extraction/__init__.py`
- Create: `tests/test_merge.py`

**Step 1: Write failing tests**

Create `tests/test_merge.py`:

```python
import pytest
import json
from unittest.mock import MagicMock, patch
import sys
from pydantic import BaseModel, Field
from typing import Optional


class InvoiceSchema(BaseModel):
    invoice_number: Optional[str] = None
    vendor: Optional[str] = None
    total: Optional[float] = None
    line_items: list[str] = Field(default_factory=list)


@pytest.fixture
def mock_modules():
    mock_openai = MagicMock()
    mock_instructor = MagicMock()
    with patch.dict(sys.modules, {
        "openai": mock_openai,
        "instructor": mock_instructor,
    }):
        yield mock_openai, mock_instructor


def test_merge_extractions_builds_prompt(mock_modules):
    """merge_extractions sends all partials to the LLM in one prompt."""
    from doc2json.core.extraction import ExtractionEngine

    mock_openai, mock_instructor = mock_modules
    mock_client = MagicMock()
    mock_openai.OpenAI.return_value = mock_client

    # Setup: mock the instructor client's create_with_completion
    merged_result = InvoiceSchema(
        invoice_number="INV-001",
        vendor="Acme",
        total=100.0,
        line_items=["Widget", "Gadget"],
    )
    mock_instructor.from_openai.return_value.chat.completions.create_with_completion.return_value = (
        merged_result,
        MagicMock(usage=MagicMock(prompt_tokens=100, completion_tokens=50)),
    )

    engine = ExtractionEngine(provider="ollama", model="test")
    engine._get_client()  # initialize

    partials = [
        InvoiceSchema(invoice_number="INV-001", vendor="Acme"),
        InvoiceSchema(total=100.0, line_items=["Widget", "Gadget"]),
    ]

    response = engine.merge_extractions(partials, InvoiceSchema)
    assert response.data == merged_result

    # Verify the prompt was called with all partials
    call_args = mock_instructor.from_openai.return_value.chat.completions.create_with_completion.call_args
    prompt_content = call_args.kwargs["messages"][0]["content"]
    assert "INV-001" in prompt_content
    assert "Widget" in prompt_content


def test_merge_extractions_returns_token_usage(mock_modules):
    """merge_extractions returns token usage from the merge call."""
    from doc2json.core.extraction import ExtractionEngine

    mock_openai, mock_instructor = mock_modules
    mock_client = MagicMock()
    mock_openai.OpenAI.return_value = mock_client

    merged_result = InvoiceSchema(invoice_number="INV-001")
    mock_usage = MagicMock(prompt_tokens=200, completion_tokens=100)
    mock_instructor.from_openai.return_value.chat.completions.create_with_completion.return_value = (
        merged_result,
        MagicMock(usage=mock_usage),
    )

    engine = ExtractionEngine(provider="ollama", model="test")
    engine._get_client()

    response = engine.merge_extractions([InvoiceSchema()], InvoiceSchema)
    assert response.tokens is not None
    assert response.tokens.input_tokens == 200
    assert response.tokens.output_tokens == 100
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_merge.py -v`
Expected: FAIL — `AttributeError: 'ExtractionEngine' object has no attribute 'merge_extractions'`

**Step 3: Implement merge_extractions**

Add this method to `ExtractionEngine` in `doc2json/core/extraction/__init__.py`, after the `extract_with_metadata` method:

```python
    def merge_extractions(
        self, partials: list[BaseModel], schema: Type[BaseModel]
    ) -> ExtractionResponse:
        """Merge multiple partial extractions into one coherent result.

        Used when a document is chunked: each chunk produces a partial extraction,
        and this method asks the LLM to combine them into a single schema instance.

        Args:
            partials: List of partial extraction results (same schema type)
            schema: Pydantic model class for the output

        Returns:
            ExtractionResponse with merged data and token usage
        """
        client = self._get_client()

        # Build merge prompt with all partial extractions
        partials_text = ""
        for i, partial in enumerate(partials):
            partial_json = json.dumps(partial.model_dump(mode="json"), indent=2)
            partials_text += f"\nPartial extraction {i + 1} (from section {i + 1} of the document):\n{partial_json}\n"

        prompt = f"""Merge these partial extractions from different sections of the same document into one coherent result.
Deduplicate list items. Resolve conflicts by preferring the most complete value.
Combine all information — do not drop fields that appear in only one partial.

{partials_text}

Return a single merged result."""

        def _do_merge():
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

        result = self._call_with_retry(_do_merge)

        if isinstance(result, tuple) and len(result) == 2:
            data, completion = result
            tokens = _extract_token_usage(completion)
            return ExtractionResponse(data=data, tokens=tokens)

        return ExtractionResponse(data=result, tokens=None)
```

**Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_merge.py -v`
Expected: All PASS

**Step 5: Commit**

```bash
git add doc2json/core/extraction/__init__.py tests/test_merge.py
git commit -m "feat: add merge_extractions method to ExtractionEngine"
```

---

### Task 4: Add grounding data model to ExtractionResult

**Files:**
- Modify: `doc2json/models/result.py`
- Modify: `tests/test_models.py`

**Step 1: Write failing test**

Add to the end of `tests/test_models.py`:

```python
class TestGrounding:
    def test_grounding_in_output_dict(self):
        from doc2json.models.result import ExtractionResult, FieldGrounding, Grounding

        grounding = Grounding(
            chunks_used=2,
            total_chars=10000,
            fields={
                "title": FieldGrounding(chunks=[0], char_start=0, char_end=5000),
                "items": FieldGrounding(chunks=[0, 1], char_start=0, char_end=10000),
            },
        )
        result = ExtractionResult(
            source_file="test.pdf",
            schema_name="test",
            schema_version="1",
            data={"title": "Hello", "items": ["a", "b"]},
            grounding=grounding,
        )
        output = result.to_output_dict()
        assert "_grounding" in output
        assert output["_grounding"]["chunks_used"] == 2
        assert output["_grounding"]["fields"]["title"]["chunks"] == [0]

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

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_models.py::TestGrounding -v`
Expected: FAIL — `ImportError: cannot import name 'FieldGrounding' from 'doc2json.models.result'`

**Step 3: Add grounding models and integrate into ExtractionResult**

Add to `doc2json/models/result.py`, before the `ExtractionResult` class:

```python
class FieldGrounding(BaseModel):
    """Source location for a single field's extracted value."""
    chunks: list[int] = Field(description="Which chunk(s) contributed this field")
    char_start: int = Field(description="Start offset in original document")
    char_end: int = Field(description="End offset in original document")


class Grounding(BaseModel):
    """Source grounding metadata for a chunked extraction."""
    chunks_used: int = Field(description="Total number of chunks")
    total_chars: int = Field(description="Total characters in original document")
    fields: dict[str, FieldGrounding] = Field(
        default_factory=dict,
        description="Per-field source location mapping"
    )
```

Add a new field to `ExtractionResult`:

```python
    grounding: Optional[Grounding] = Field(
        default=None,
        description="Source grounding metadata (present when chunking was used)"
    )
```

Add grounding output to `ExtractionResult.to_output_dict()`, after the assessment block:

```python
        # Add grounding if present
        if self.grounding:
            result["_grounding"] = {
                "chunks_used": self.grounding.chunks_used,
                "total_chars": self.grounding.total_chars,
                "fields": {
                    name: {
                        "chunks": fg.chunks,
                        "char_start": fg.char_start,
                        "char_end": fg.char_end,
                    }
                    for name, fg in self.grounding.fields.items()
                },
            }
```

**Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_models.py::TestGrounding -v`
Expected: PASS

**Step 5: Commit**

```bash
git add doc2json/models/result.py tests/test_models.py
git commit -m "feat: add grounding data model to ExtractionResult"
```

---

### Task 5: Integrate chunking strategy into the extraction engine

**Files:**
- Modify: `doc2json/core/engine.py`
- Create: `tests/test_chunk_integration.py`

**Step 1: Write failing test**

Create `tests/test_chunk_integration.py`:

```python
import pytest
from unittest.mock import MagicMock, patch, PropertyMock
from pydantic import BaseModel, Field
from typing import Optional

from doc2json.config.loader import SchemaConfig, LargeDocStrategy
from doc2json.core.chunking import TextChunk
from doc2json.models.result import Grounding


class TestSchema(BaseModel):
    title: Optional[str] = None
    items: list[str] = Field(default_factory=list)


class TestChunkIntegration:
    @patch("doc2json.core.engine.chunk_text")
    @patch("doc2json.core.engine.ExtractionEngine")
    def test_chunk_strategy_calls_chunk_text(self, MockEngine, mock_chunk_text):
        """When strategy is CHUNK and doc exceeds max_chars, chunk_text is called."""
        from doc2json.core.engine import SchemaTool

        # Setup: large document text
        large_text = "x" * 200_000
        mock_chunk_text.return_value = [
            TextChunk(text="x" * 100_000, index=0, char_start=0, char_end=100_000),
            TextChunk(text="x" * 100_000, index=1, char_start=100_000, char_end=200_000),
        ]

        schema_config = SchemaConfig(
            name="test",
            large_doc_strategy=LargeDocStrategy.CHUNK,
            max_chars=100_000,
        )

        # Call the internal method that applies size strategy
        tool = SchemaTool.__new__(SchemaTool)
        tool.logger = MagicMock()
        text, was_truncated, chunks = tool._apply_size_strategy(
            large_text,
            MagicMock(char_count=200_000, is_large=True, exceeds_limit=MagicMock(return_value=True)),
            schema_config,
        )

        mock_chunk_text.assert_called_once_with(large_text, 100_000)
        assert chunks is not None
        assert len(chunks) == 2
        assert was_truncated is False
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_chunk_integration.py -v`
Expected: FAIL — `_apply_size_strategy` returns a 2-tuple, not a 3-tuple

**Step 3: Modify engine to support chunking**

In `doc2json/core/engine.py`:

**3a.** Add import at top:

```python
from doc2json.core.chunking import chunk_text, TextChunk
```

**3b.** Change `_apply_size_strategy` return type from `Tuple[str, bool]` to `Tuple[str, bool, Optional[list[TextChunk]]]`. Update the method signature:

```python
    def _apply_size_strategy(
        self, text: str, doc_info: DocumentInfo, schema_config: SchemaConfig
    ) -> Tuple[str, bool, Optional[list]]:
```

All existing return statements get a third element `None`:
- `return text, False, None` (for under-limit, full strategy)
- `return truncated_text, True, None` (for truncate)
- The fail case raises an exception (no change)

**3c.** Add the `CHUNK` case before the final `return text, False, None`:

```python
        elif strategy == LargeDocStrategy.CHUNK:
            self.logger.info(
                f"Chunking document ({doc_info.char_count:,} chars) into "
                f"chunks of ~{max_chars:,} chars"
            )
            chunks = chunk_text(text, max_chars)
            self.logger.info(f"Split into {len(chunks)} chunks")
            return text, False, chunks
```

**3d.** Update the caller in `_run_extraction`. Change the line:

```python
                    text, was_truncated = self._apply_size_strategy(
                        text, doc_info, schema_config
                    )
```

to:

```python
                    text, was_truncated, chunks = self._apply_size_strategy(
                        text, doc_info, schema_config
                    )
```

**3e.** After the `_apply_size_strategy` call and before the existing `extract_with_metadata` call, add the chunked extraction path:

```python
                    if chunks:
                        # Chunked extraction: extract each chunk, then merge
                        from doc2json.models.result import Grounding, FieldGrounding

                        partials = []
                        chunk_tokens = TokenUsage(input_tokens=0, output_tokens=0)
                        context_tail = ""

                        for chunk in chunks:
                            # Build prompt with cross-chunk context
                            if context_tail:
                                chunk_prompt = (
                                    f"[Previous context — do not extract from this section]\n"
                                    f"{context_tail}\n\n"
                                    f"[Document text — extract from this section]\n"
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

                            # Keep tail of this chunk as context for next
                            context_tail = chunk.text[-500:] if len(chunk.text) > 500 else chunk.text

                        # Merge partial extractions
                        merge_response = engine.merge_extractions(partials, schema_class)
                        extracted = merge_response.data
                        if merge_response.tokens:
                            chunk_tokens = TokenUsage(
                                input_tokens=chunk_tokens.input_tokens + merge_response.tokens.input_tokens,
                                output_tokens=chunk_tokens.output_tokens + merge_response.tokens.output_tokens,
                            )
                        extract_tokens = chunk_tokens

                        # Build grounding: track which chunks had non-empty fields
                        field_sources = {}
                        for field_name in schema_class.model_fields:
                            contributing_chunks = []
                            for i, partial in enumerate(partials):
                                val = getattr(partial, field_name, None)
                                if val is not None and val != "" and val != [] and val != {}:
                                    contributing_chunks.append(i)
                            if contributing_chunks:
                                first_chunk = chunks[contributing_chunks[0]]
                                last_chunk = chunks[contributing_chunks[-1]]
                                field_sources[field_name] = FieldGrounding(
                                    chunks=contributing_chunks,
                                    char_start=first_chunk.char_start,
                                    char_end=last_chunk.char_end,
                                )

                        grounding = Grounding(
                            chunks_used=len(chunks),
                            total_chars=doc_info.char_count,
                            fields=field_sources,
                        )
                    else:
                        # Standard single-pass extraction
                        extract_response = engine.extract_with_metadata(text, schema_class)
                        extracted = extract_response.data
                        extract_tokens = extract_response.tokens
                        grounding = None
```

**3f.** Remove the old extraction lines that are now inside the else block:

```python
                    # These lines are replaced by the if/else above:
                    # extract_response = engine.extract_with_metadata(text, schema_class)
                    # extracted = extract_response.data
                    # extract_tokens = extract_response.tokens
```

**3g.** Add `grounding=grounding` to the `ExtractionResult` constructor:

```python
                    result = ExtractionResult(
                        source_file=doc_ref.name,
                        schema_name=schema_name,
                        schema_version=schema_version,
                        data=extracted.model_dump(mode="json"),
                        truncated=was_truncated,
                        original_chars=doc_info.char_count if was_truncated else None,
                        grounding=grounding,
                    )
```

**Step 4: Run tests**

Run: `uv run pytest tests/test_chunk_integration.py tests/test_chunking.py -v`
Expected: All PASS

Run: `uv run pytest -v` (full suite)
Expected: All pass (no regressions in existing tests)

**Step 5: Commit**

```bash
git add doc2json/core/engine.py tests/test_chunk_integration.py
git commit -m "feat: integrate chunk strategy into extraction pipeline with grounding"
```

---

### Task 6: Add `review` CLI command with HTML visualization

**Files:**
- Create: `doc2json/core/visualization.py`
- Modify: `doc2json/cli/main.py`
- Create: `tests/test_visualization.py`

**Step 1: Write failing tests**

Create `tests/test_visualization.py`:

```python
import json
import pytest
from doc2json.core.visualization import generate_review_html


class TestGenerateReviewHtml:
    def test_basic_html_generation(self):
        """Generates valid HTML with extraction data."""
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

    def test_html_includes_grounding_highlights(self):
        """When grounding is present, source text regions are highlighted."""
        records = [
            {
                "_source_file": "test.pdf",
                "_schema": "invoice",
                "title": "Hello",
                "_grounding": {
                    "chunks_used": 1,
                    "total_chars": 100,
                    "fields": {
                        "title": {"chunks": [0], "char_start": 0, "char_end": 50},
                    },
                },
            }
        ]
        source_texts = {"test.pdf": "Hello world this is a test document with some text.Extra text here."}

        html = generate_review_html(records, source_texts, schema_name="invoice")
        # Should contain a highlight span for the grounded region
        assert 'class="highlight"' in html or 'class="grounded"' in html

    def test_html_with_no_grounding(self):
        """HTML works without grounding data."""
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

    def test_html_self_contained(self):
        """HTML includes inline CSS and JS (no external dependencies)."""
        records = [{"_source_file": "a.pdf", "_schema": "t", "x": 1}]
        source_texts = {"a.pdf": "text"}

        html = generate_review_html(records, source_texts, schema_name="t")
        assert "<style>" in html
```

**Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_visualization.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'doc2json.core.visualization'`

**Step 3: Implement visualization module**

Create `doc2json/core/visualization.py`:

```python
"""Generate standalone HTML review pages for extraction results."""

import html
import json
from typing import Any

# Color palette for field highlighting
FIELD_COLORS = [
    "#FBBF24", "#34D399", "#60A5FA", "#F87171", "#A78BFA",
    "#FB923C", "#2DD4BF", "#818CF8", "#FB7185", "#4ADE80",
]


def generate_review_html(
    records: list[dict[str, Any]],
    source_texts: dict[str, str],
    schema_name: str,
) -> str:
    """Generate a standalone HTML file for reviewing extraction results.

    Args:
        records: List of extraction result dicts (from JSONL)
        source_texts: Mapping of source_file name -> original document text
        schema_name: Name of the schema for the page title

    Returns:
        Complete HTML string
    """
    doc_sections = []
    for i, record in enumerate(records):
        source_file = record.get("_source_file", f"document_{i}")
        source_text = source_texts.get(source_file, "")
        grounding = record.get("_grounding")
        assessment = record.get("_assessment")

        # Extract user data fields (skip metadata fields)
        data_fields = {
            k: v for k, v in record.items()
            if not k.startswith("_")
        }

        # Build highlighted source text
        highlighted_text = _highlight_source(source_text, grounding, data_fields)

        # Build field list
        fields_html = _render_fields(data_fields, grounding)

        # Assessment badge
        assessment_html = ""
        if assessment:
            status = assessment.get("review_status", "unknown")
            badge_class = {
                "no_review_needed": "badge-green",
                "suggested_review": "badge-yellow",
                "needs_review": "badge-red",
            }.get(status, "badge-gray")
            notes = html.escape(assessment.get("review_notes", ""))
            assessment_html = f'<span class="badge {badge_class}">{status}</span>'
            if notes:
                assessment_html += f'<p class="review-notes">{notes}</p>'

        doc_sections.append(f"""
        <div class="document" id="doc-{i}">
            <h2>{html.escape(source_file)} {assessment_html}</h2>
            <div class="panels">
                <div class="panel source-panel">
                    <h3>Source Text</h3>
                    <pre class="source-text">{highlighted_text}</pre>
                </div>
                <div class="panel fields-panel">
                    <h3>Extracted Fields</h3>
                    {fields_html}
                </div>
            </div>
        </div>
        """)

    nav_items = "".join(
        f'<a href="#doc-{i}" class="nav-item">{html.escape(r.get("_source_file", f"doc_{i}"))}</a>'
        for i, r in enumerate(records)
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>doc2json Review: {html.escape(schema_name)}</title>
<style>
    * {{ margin: 0; padding: 0; box-sizing: border-box; }}
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #f8fafc; color: #1e293b; }}
    .header {{ background: #0f172a; color: white; padding: 1rem 2rem; }}
    .header h1 {{ font-size: 1.25rem; font-weight: 600; }}
    .header .meta {{ color: #94a3b8; font-size: 0.875rem; margin-top: 0.25rem; }}
    .nav {{ background: #1e293b; padding: 0.5rem 2rem; display: flex; gap: 0.5rem; overflow-x: auto; }}
    .nav-item {{ color: #94a3b8; text-decoration: none; padding: 0.375rem 0.75rem; border-radius: 0.375rem; font-size: 0.8rem; white-space: nowrap; }}
    .nav-item:hover {{ background: #334155; color: white; }}
    .document {{ padding: 1.5rem 2rem; border-bottom: 1px solid #e2e8f0; }}
    .document h2 {{ font-size: 1.1rem; margin-bottom: 1rem; display: flex; align-items: center; gap: 0.5rem; }}
    .panels {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1.5rem; }}
    .panel {{ background: white; border: 1px solid #e2e8f0; border-radius: 0.5rem; padding: 1rem; max-height: 600px; overflow-y: auto; }}
    .panel h3 {{ font-size: 0.875rem; font-weight: 600; color: #64748b; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 0.75rem; }}
    .source-text {{ white-space: pre-wrap; word-wrap: break-word; font-size: 0.8rem; line-height: 1.6; font-family: 'SF Mono', Monaco, 'Courier New', monospace; }}
    .grounded {{ padding: 1px 2px; border-radius: 2px; cursor: pointer; }}
    .grounded:hover {{ outline: 2px solid #0f172a; }}
    .field-row {{ padding: 0.5rem 0; border-bottom: 1px solid #f1f5f9; }}
    .field-row:last-child {{ border-bottom: none; }}
    .field-name {{ font-weight: 600; font-size: 0.8rem; color: #475569; }}
    .field-value {{ font-size: 0.85rem; margin-top: 0.25rem; }}
    .field-source {{ font-size: 0.7rem; color: #94a3b8; margin-top: 0.125rem; }}
    .badge {{ font-size: 0.7rem; padding: 0.125rem 0.5rem; border-radius: 1rem; font-weight: 600; }}
    .badge-green {{ background: #dcfce7; color: #166534; }}
    .badge-yellow {{ background: #fef9c3; color: #854d0e; }}
    .badge-red {{ background: #fee2e2; color: #991b1b; }}
    .badge-gray {{ background: #f1f5f9; color: #475569; }}
    .review-notes {{ font-size: 0.8rem; color: #64748b; margin-top: 0.5rem; font-style: italic; }}
    .color-dot {{ display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 4px; }}
</style>
</head>
<body>
    <div class="header">
        <h1>doc2json Review</h1>
        <div class="meta">Schema: {html.escape(schema_name)} &middot; {len(records)} document(s)</div>
    </div>
    <div class="nav">{nav_items}</div>
    {"".join(doc_sections)}
</body>
</html>"""


def _highlight_source(
    text: str, grounding: dict | None, data_fields: dict
) -> str:
    """Apply color highlights to source text based on grounding data."""
    if not grounding or not text:
        return html.escape(text)

    fields_info = grounding.get("fields", {})
    if not fields_info:
        return html.escape(text)

    # Build a list of (char_start, char_end, field_name, color_index) intervals
    intervals = []
    field_names = sorted(fields_info.keys())
    for idx, field_name in enumerate(field_names):
        info = fields_info[field_name]
        intervals.append((
            info["char_start"],
            info["char_end"],
            field_name,
            idx % len(FIELD_COLORS),
        ))

    # Sort by start position
    intervals.sort(key=lambda x: x[0])

    # Build highlighted HTML
    result = []
    pos = 0
    for char_start, char_end, field_name, color_idx in intervals:
        # Don't overlap with previous intervals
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

    # Remaining text
    if pos < len(text):
        result.append(html.escape(text[pos:]))

    return "".join(result)


def _render_fields(data_fields: dict, grounding: dict | None) -> str:
    """Render extracted fields as HTML rows."""
    fields_info = grounding.get("fields", {}) if grounding else {}
    field_names = sorted(fields_info.keys()) if fields_info else []

    rows = []
    for name, value in data_fields.items():
        # Format value
        if isinstance(value, list):
            value_str = html.escape(json.dumps(value, indent=2))
            value_html = f"<pre>{value_str}</pre>"
        elif isinstance(value, dict):
            value_str = html.escape(json.dumps(value, indent=2))
            value_html = f"<pre>{value_str}</pre>"
        else:
            value_html = html.escape(str(value)) if value is not None else "<em>null</em>"

        # Source info
        source_html = ""
        if name in fields_info:
            info = fields_info[name]
            chunks = info.get("chunks", [])
            color_idx = field_names.index(name) if name in field_names else 0
            color = FIELD_COLORS[color_idx % len(FIELD_COLORS)]
            source_html = (
                f'<div class="field-source">'
                f'<span class="color-dot" style="background:{color}"></span>'
                f'Chunk(s) {", ".join(str(c) for c in chunks)} '
                f'(chars {info["char_start"]:,}–{info["char_end"]:,})'
                f'</div>'
            )

        rows.append(
            f'<div class="field-row">'
            f'<div class="field-name">{html.escape(name)}</div>'
            f'<div class="field-value">{value_html}</div>'
            f'{source_html}'
            f'</div>'
        )

    return "".join(rows)
```

**Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_visualization.py -v`
Expected: All PASS

**Step 5: Commit**

```bash
git add doc2json/core/visualization.py tests/test_visualization.py
git commit -m "feat: add HTML visualization module for extraction review"
```

---

### Task 7: Add `review` CLI command

**Files:**
- Modify: `doc2json/cli/main.py`

**Step 1: Add the review command**

Add this command to `doc2json/cli/main.py`, after the `apply` command:

```python
@cli.command()
@click.option("--schema", "-s", help="Schema to review")
def review(schema):
    """Generate an HTML review of extraction results."""
    try:
        config = load_config()
        schema_config = _get_schema_config(config, schema)
        schema_name = schema_config.name

        # Find JSONL output
        output_path = Path(f"outputs/{schema_name}.jsonl")
        if not output_path.exists():
            click.echo(f"No extraction output found at {output_path}", err=True)
            click.echo(f"Run 'doc2json extract --schema {schema_name}' first.", err=True)
            return

        # Load extraction records
        records = []
        with open(output_path) as f:
            for line in f:
                line = line.strip()
                if line:
                    records.append(json.loads(line))

        if not records:
            click.echo("No extraction records found.", err=True)
            return

        click.echo(f"Loaded {len(records)} extraction(s) from {output_path}")

        # Re-parse source documents to get original text
        from doc2json.core.parsers import parse_document

        source_config = config.get_source_config(schema_config)
        source_texts = {}
        for record in records:
            source_file = record.get("_source_file", "")
            if source_file and source_file not in source_texts:
                # Try to find and parse the source file
                source_path = Path(source_config.config.get("path", f"sources/{schema_name}")) / source_file
                if source_path.exists():
                    try:
                        source_texts[source_file] = parse_document(str(source_path))
                    except Exception as e:
                        click.echo(f"Warning: Could not parse {source_file}: {e}")
                        source_texts[source_file] = f"[Could not parse: {e}]"
                else:
                    source_texts[source_file] = "[Source file not found]"

        # Generate HTML
        from doc2json.core.visualization import generate_review_html

        html_content = generate_review_html(records, source_texts, schema_name=schema_name)

        # Write output
        review_path = Path(f"outputs/{schema_name}_review.html")
        review_path.parent.mkdir(parents=True, exist_ok=True)
        review_path.write_text(html_content)

        click.echo(f"Wrote review to: {review_path}")
        click.echo(f"Open in browser: open {review_path}")

    except Exception as e:
        click.echo(f"Error: {e}", err=True)
```

**Step 2: Run full test suite**

Run: `uv run pytest -v`
Expected: All PASS (no regressions)

**Step 3: Commit**

```bash
git add doc2json/cli/main.py
git commit -m "feat: add review CLI command for HTML extraction visualization"
```

---

### Task 8: Update documentation

**Files:**
- Modify: `docs/reference.md`
- Modify: `CLAUDE.md`

**Step 1: Add chunk strategy and review command to docs/reference.md**

Add to the relevant sections of `docs/reference.md`:

Under the `large_doc_strategy` config documentation, add:
```
- `chunk`: Split document into chunks at paragraph boundaries, extract each independently, merge with LLM. Adds source grounding metadata.
```

Add a new section for the review command:
```markdown
### `doc2json review`

Generate an HTML review page for extraction results.

```bash
doc2json review --schema invoice
```

Opens `outputs/invoice_review.html` — a two-panel view showing:
- **Left**: Original document text with highlighted source regions (when chunking was used)
- **Right**: Extracted field values with source provenance

Requires a prior extraction run (`doc2json extract`).
```

**Step 2: Update CLAUDE.md**

Add `chunk` to the document size handling section. Add `review` to the CLI commands.

**Step 3: Commit**

```bash
git add docs/reference.md CLAUDE.md
git commit -m "docs: add chunk strategy and review command documentation"
```

---

### Task 9: Final verification

**Step 1: Run full test suite**

Run: `uv run pytest -v`
Expected: All tests PASS

**Step 2: Verify CLI help includes review command**

Run: `uv run doc2json --help`
Expected: Shows `review` in command list

**Step 3: Verify chunk strategy is accepted in config**

Run: `uv run python -c "from doc2json.config.loader import LargeDocStrategy; print(LargeDocStrategy.CHUNK)"`
Expected: `LargeDocStrategy.CHUNK`
