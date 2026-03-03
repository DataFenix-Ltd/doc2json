# Smart Chunking, Source Grounding & HTML Visualization Design

## Goal

Add three connected features inspired by Google's langextract:

1. **Smart chunking** — a new `large_doc_strategy: chunk` that splits large documents at paragraph/sentence boundaries, extracts each chunk independently, and uses an LLM merge pass to produce one coherent result
2. **Source grounding** — field-level tracking of which chunk (and character range) each extracted value came from
3. **HTML visualization** — a `doc2json review` CLI command that renders extractions with highlighted source regions

## Architecture

The features build on each other: chunking produces chunk metadata, grounding uses that metadata to track field provenance, and visualization renders grounding data as highlighted HTML.

Small documents (under `max_chars`) are unaffected — no chunking, no extra LLM calls.

---

## Layer 1: Smart Chunking

### Config

```yaml
schemas:
  - name: invoice
    large_doc_strategy: chunk   # new option (alongside full, truncate, fail)
    max_chars: 100_000          # target chunk size
```

### New module: `doc2json/core/chunking.py`

```python
@dataclass
class TextChunk:
    text: str
    index: int         # 0-based chunk number
    char_start: int    # start offset in original document
    char_end: int      # end offset in original document

def chunk_text(text: str, max_chars: int) -> list[TextChunk]:
    """Split text into chunks at paragraph boundaries, each <= max_chars."""
```

**Chunking algorithm:**
1. Split text at double newlines (paragraphs)
2. Greedily pack paragraphs into chunks up to `max_chars`
3. If a single paragraph exceeds `max_chars`, fall back to sentence splitting (`. ` `! ` `? ` boundaries)
4. If a single sentence exceeds `max_chars`, hard-split at `max_chars` (rare edge case)
5. Each chunk records its character offset range in the original text

### Cross-chunk context

Each chunk's extraction prompt includes the last ~500 characters of the previous chunk, labeled as context:

```
[Previous context — do not extract from this section]
...last 500 chars of previous chunk...

[Document text — extract from this section]
...current chunk text...
```

This helps the LLM resolve references that span chunk boundaries (e.g., "the vendor mentioned above").

### LLM merge pass

After all chunks are extracted independently, a merge LLM call combines the partial results:

**New method:** `ExtractionEngine.merge_extractions(partials: list[BaseModel], schema: Type[BaseModel]) -> ExtractionResponse`

**Merge prompt:**

```
Merge these partial extractions from different sections of the same document into one coherent result.
Deduplicate list items. Resolve conflicts by preferring the most complete value.

Partial extraction 1 (from beginning of document):
{json}

Partial extraction 2 (from middle of document):
{json}

...

Return a single instance of the schema with all data combined.
```

The merge uses `response_model=schema` (same Pydantic schema), so the output is a valid schema instance.

### Engine integration

In `engine.py:_run_extraction()`, when strategy is `chunk` and document exceeds `max_chars`:

1. `chunk_text(text, max_chars)` → list of TextChunks
2. For each chunk: `engine.extract_with_metadata(chunk_prompt, schema_class)` → partial result
3. `engine.merge_extractions(partials, schema_class)` → merged result
4. Continue with merged result (grounding metadata attached)

Documents under `max_chars` skip all of this — single extraction call as before.

### New config enum value

Add `CHUNK = "chunk"` to `LargeDocStrategy` in `config/loader.py`.

---

## Layer 2: Source Grounding

### Data model

```python
@dataclass
class FieldGrounding:
    chunks: list[int]       # which chunk(s) contributed this field
    char_start: int         # start offset in original document
    char_end: int           # end offset in original document

@dataclass
class Grounding:
    chunks_used: int
    total_chars: int
    fields: dict[str, FieldGrounding]
```

### How it works

1. After each chunk extraction, record which top-level fields had non-empty values
2. Map each field → the chunk(s) that produced it → character range
3. Attach to `ExtractionResult` as grounding metadata

### JSONL output

```json
{
  "_source_file": "long-contract.pdf",
  "_schema": "contract",
  "_grounding": {
    "chunks_used": 3,
    "total_chars": 45000,
    "fields": {
      "party_a": {"chunks": [0], "char_start": 0, "char_end": 15000},
      "party_b": {"chunks": [0], "char_start": 0, "char_end": 15000},
      "clauses": {"chunks": [0, 1, 2], "char_start": 0, "char_end": 45000},
      "effective_date": {"chunks": [2], "char_start": 30000, "char_end": 45000}
    }
  },
  "party_a": "Acme Corp",
  ...
}
```

For non-chunked documents: no `_grounding` field (the whole document is the source).

---

## Layer 3: HTML Visualization

### CLI command

```bash
doc2json review --schema NAME
# Output: outputs/{name}_review.html
```

### What it shows

- **Left panel:** original document text with highlighted regions, color-coded by field
- **Right panel:** extracted field values with source chunk references
- **Interaction:** hover on a field value → highlights the source region in the document text
- **Assessment:** shows review status and notes if present
- **Multi-document:** navigation to step through each document in the extraction run

### Implementation

**New module:** `doc2json/core/visualization.py`

- Generates a self-contained HTML file (inline CSS/JS, no external dependencies)
- Template-based: Python string formatting for HTML generation
- Reads JSONL output for extraction data + grounding
- Re-parses source documents to get original text for highlighting

**Data flow:**
1. Read `outputs/{name}.jsonl` → extraction results with `_grounding`
2. For each document: re-parse source file → get original text
3. Apply character-range highlights based on grounding data
4. Render HTML with two-panel layout

### New file in CLI

Add `review` command to `doc2json/cli/main.py` that:
1. Loads config
2. Finds JSONL output for the schema
3. Calls visualization module
4. Writes HTML and prints the output path

---

## Files Changed Summary

| File | Change |
|------|--------|
| `doc2json/core/chunking.py` | **New** — chunking algorithm + TextChunk dataclass |
| `doc2json/core/visualization.py` | **New** — HTML generation |
| `doc2json/core/extraction/__init__.py` | Add `merge_extractions()` method |
| `doc2json/core/engine.py` | Integrate chunking strategy in `_run_extraction()` |
| `doc2json/config/loader.py` | Add `CHUNK` to `LargeDocStrategy` enum |
| `doc2json/models/result.py` | Add grounding fields to `ExtractionResult` |
| `doc2json/cli/main.py` | Add `review` command |
| `tests/test_chunking.py` | **New** — chunking unit tests |
| `tests/test_visualization.py` | **New** — visualization unit tests |

## Not Changed

- Existing strategies (`full`, `truncate`, `fail`) — untouched
- Small document pipeline — no extra LLM calls
- Destination connectors — grounding is just extra fields in JSONL
- Parser registry — parsers remain unchanged
