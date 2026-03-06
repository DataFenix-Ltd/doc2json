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
        assert "not in source" in html
        assert "could not locate" in html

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
