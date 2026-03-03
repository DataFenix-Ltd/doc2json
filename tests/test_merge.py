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
    engine._get_client()

    partials = [
        InvoiceSchema(invoice_number="INV-001", vendor="Acme"),
        InvoiceSchema(total=100.0, line_items=["Widget", "Gadget"]),
    ]

    response = engine.merge_extractions(partials, InvoiceSchema)
    assert response.data == merged_result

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
    mock_usage = MagicMock(spec=["prompt_tokens", "completion_tokens"])
    mock_usage.prompt_tokens = 200
    mock_usage.completion_tokens = 100
    mock_completion = MagicMock(spec=["usage"])
    mock_completion.usage = mock_usage
    mock_instructor.from_openai.return_value.chat.completions.create_with_completion.return_value = (
        merged_result,
        mock_completion,
    )

    engine = ExtractionEngine(provider="ollama", model="test")
    engine._get_client()

    response = engine.merge_extractions([InvoiceSchema()], InvoiceSchema)
    assert response.tokens is not None
    assert response.tokens.input_tokens == 200
    assert response.tokens.output_tokens == 100
