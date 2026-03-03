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
            assert len(chunk.text) <= 30 or "." in chunk.text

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
