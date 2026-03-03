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
        assert 'class="grounded"' in html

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
