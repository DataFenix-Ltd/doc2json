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
        instance = Grounded(
            title="ML", title_evidence="quote",
            summary="A field", summary_evidence="quote",
            subtopics=[{
                "title": "History", "title_evidence": "History of ML",
                "content": "text", "content_evidence": "some content",
            }],
        )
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


class TestAlignEvidences:
    """Tests for aligning evidence quotes to source text positions."""

    def test_exact_match(self):
        from doc2json.core.grounding import align_evidences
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


class TestBuildGrounding:
    """Tests for building complete Grounding objects."""

    def test_build_basic_grounding(self):
        from doc2json.core.grounding import build_grounding
        source = "Hello world. Goodbye world."
        evidences = {"title": ["Hello world"], "farewell": ["Goodbye world"]}
        grounding = build_grounding(evidences, source, mode="basic")
        assert grounding.mode == "basic"
        assert "title" in grounding.fields
        assert grounding.fields["title"].evidences[0].alignment == "exact"
        assert "farewell" in grounding.fields

    def test_build_skips_empty_fields(self):
        from doc2json.core.grounding import build_grounding
        source = "Hello world."
        evidences = {"title": ["Hello world"], "empty": []}
        grounding = build_grounding(evidences, source, mode="basic")
        assert "title" in grounding.fields
        assert "empty" not in grounding.fields
