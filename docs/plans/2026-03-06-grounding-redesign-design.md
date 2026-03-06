# Grounding Redesign: LLM-Sourced Evidence

## Goal

Replace the current chunk-range grounding (which highlights entire chunks and is useless for review) with LLM-sourced evidence quotes aligned to exact character positions in the source text, inspired by Google's LangExtract.

## Problem

The current grounding tracks which chunk indices had non-empty values and maps those to character ranges. For a 135K document split into 2 chunks, every field highlights 67K+ characters — the entire document. The review visualization is meaningless.

LangExtract solves this by having the LLM return verbatim source quotes per extraction, then aligning those quotes to exact positions using fuzzy text matching.

## Architecture

### Grounding Modes

Three config levels, default off:

```yaml
schemas:
  - name: topics
    grounding: basic    # off (default) | basic | full
```

- **off** — no grounding, no extra tokens, fastest
- **basic** — one evidence quote per top-level field
- **full** — evidence per leaf value in nested types, capped at 5 per field. CLI prints warning about token cost

### Core Mechanism: Wrapper Schema

At extraction time, dynamically build a wrapper Pydantic model that pairs each field with an `_evidence` field. The LLM fills both in one call.

**basic mode** — one evidence per top-level field:

```python
# Original
class Schema(BaseModel):
    title: str
    summary: str
    subtopics: list[Subtopic]

# Generated wrapper
class GroundedSchema(BaseModel):
    title: str
    title_evidence: str  # "Verbatim quote from source text"
    summary: str
    summary_evidence: str
    subtopics: list[Subtopic]
    subtopics_evidence: str
```

**full mode** — evidence per leaf in nested types (capped at 5 items):

```python
class GroundedSubtopic(BaseModel):
    title: str
    title_evidence: str
    content: str
    content_evidence: str

class GroundedSchema(BaseModel):
    title: str
    title_evidence: str
    summary: str
    summary_evidence: str
    subtopics: list[GroundedSubtopic]
```

After extraction, evidence fields are stripped out, used for alignment, and stored as separate grounding metadata. The user's schema is never modified.

### Post-Extraction Alignment

1. Try `source_text.find(quote)` — exact substring match
2. If not found, `difflib.SequenceMatcher` on sliding window over source text, pick best match above 0.6 threshold
3. Below threshold: mark as `"failed"` — quote saved but no highlight position

### Data Model

```python
@dataclass
class Evidence:
    quote: str                        # verbatim text from LLM
    char_start: int | None = None     # filled by alignment
    char_end: int | None = None
    alignment: str = "none"           # exact | fuzzy | failed

@dataclass
class FieldGrounding:
    evidences: list[Evidence]         # 1 for basic, up to 5 for full

@dataclass
class Grounding:
    mode: str                         # basic | full
    fields: dict[str, FieldGrounding]
```

### JSONL Output

```json
{
  "title": "Machine Learning",
  "_grounding": {
    "mode": "basic",
    "fields": {
      "title": {
        "evidences": [{
          "quote": "Machine learning (ML) is a field of study",
          "char_start": 0,
          "char_end": 42,
          "alignment": "exact"
        }]
      }
    }
  }
}
```

### Extraction Prompt Update

Current prompt is too minimal. New prompt:

**Base (always):**
```
Extract structured data from the following document according to the schema provided.
Only include information that is explicitly stated in the document.
If a field cannot be determined from the text, use null.

Document:
{text}
```

**Added when grounding is on:**
```
For each _evidence field, copy a verbatim quote from the document that supports your extracted value.
Keep quotes under 200 characters. Do not paraphrase — use the exact text from the document.
```

### Visualization

Replace chunk-range highlighting in `visualization.py`:
- Highlight each evidence span with the field's color
- Multiple evidences = multiple highlights
- Failed alignment = no highlight, evidence quote shown in fields panel with "could not locate" note
- Remove all chunk-related display logic

## Files Changed

| File | Change |
|------|--------|
| `doc2json/models/result.py` | Replace old `FieldGrounding`/`Grounding` with new `Evidence`/`FieldGrounding`/`Grounding` |
| `doc2json/core/grounding.py` | **New** — `build_grounded_schema()`, `extract_evidences()`, `align_evidences()` |
| `doc2json/core/extraction/__init__.py` | Updated prompt, integrate grounded schema when enabled |
| `doc2json/core/engine.py` | Remove old chunk-tracking grounding, use new grounding module |
| `doc2json/core/visualization.py` | Replace chunk-range highlighting with evidence-span highlighting |
| `doc2json/config/loader.py` | Add `grounding` config option (off/basic/full) |
| `doc2json/cli/main.py` | Warning when full grounding is used |

## What Stays the Same

- Chunking module — unchanged
- User schema files — unchanged (wrapper is runtime-only)
- Destination connectors — grounding is just a different `_grounding` shape
- Non-grounded extraction path — just a better prompt

## References

- [Google LangExtract](https://github.com/google/langextract) — uses `extraction_text` (verbatim quotes) + `Resolver.align()` (difflib SequenceMatcher) for character-level grounding
- [LangExtract core/data.py](https://github.com/google/langextract/blob/main/langextract/core/data.py) — `Extraction.char_interval` + `AlignmentStatus`
- [Google Developers Blog](https://developers.googleblog.com/introducing-langextract-a-gemini-powered-information-extraction-library/) — "Use exact text for extractions. Do not paraphrase."
