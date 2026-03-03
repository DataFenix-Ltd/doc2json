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
        if part:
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
    parts = re.split(r'(?<=[.!?])\s+', text)
    segments = []
    offset = start_offset
    for part in parts:
        if len(part) > max_chars:
            for i in range(0, len(part), max_chars):
                piece = part[i:i + max_chars]
                segments.append((piece, offset + i))
            offset += len(part)
        else:
            segments.append((part, offset))
            offset += len(part)
        if offset < start_offset + len(text):
            offset += 1

    return segments
