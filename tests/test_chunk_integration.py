import pytest
from unittest.mock import MagicMock, patch
from doc2json.config.loader import SchemaConfig, LargeDocStrategy
from doc2json.core.chunking import TextChunk


class TestChunkStrategyIntegration:
    def test_chunk_strategy_returns_chunks(self):
        """When strategy is CHUNK and doc exceeds max_chars, _apply_size_strategy returns chunks."""
        from doc2json.core.engine import SchemaTool

        tool = SchemaTool.__new__(SchemaTool)
        tool.logger = MagicMock()

        schema_config = SchemaConfig(
            name="test",
            large_doc_strategy=LargeDocStrategy.CHUNK,
            max_chars=100,
        )
        doc_info = MagicMock(char_count=300, is_large=True)
        doc_info.exceeds_limit.return_value = True

        text = "Para one content here.\n\nPara two content here.\n\nPara three content here and more text to make it longer."

        result_text, was_truncated, chunks = tool._apply_size_strategy(
            text, doc_info, schema_config
        )

        assert chunks is not None
        assert len(chunks) >= 2
        assert was_truncated is False
        assert result_text == text  # original text returned unchanged

    def test_non_chunk_strategy_returns_none_chunks(self):
        """Non-chunk strategies return None for chunks."""
        from doc2json.core.engine import SchemaTool

        tool = SchemaTool.__new__(SchemaTool)
        tool.logger = MagicMock()

        schema_config = SchemaConfig(
            name="test",
            large_doc_strategy=LargeDocStrategy.TRUNCATE,
            max_chars=50,
        )
        doc_info = MagicMock(char_count=200, is_large=True)
        doc_info.exceeds_limit.return_value = True

        text = "x" * 200

        result_text, was_truncated, chunks = tool._apply_size_strategy(
            text, doc_info, schema_config
        )

        assert chunks is None
        assert was_truncated is True

    def test_small_doc_no_chunks(self):
        """Small docs don't get chunked regardless of strategy."""
        from doc2json.core.engine import SchemaTool

        tool = SchemaTool.__new__(SchemaTool)
        tool.logger = MagicMock()

        schema_config = SchemaConfig(
            name="test",
            large_doc_strategy=LargeDocStrategy.CHUNK,
            max_chars=1000,
        )
        doc_info = MagicMock(char_count=50, is_large=False)
        doc_info.exceeds_limit.return_value = False

        text = "Short text."

        result_text, was_truncated, chunks = tool._apply_size_strategy(
            text, doc_info, schema_config
        )

        assert chunks is None
        assert was_truncated is False
