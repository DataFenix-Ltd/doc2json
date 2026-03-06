"""Dynamic schema wrapping for LLM-sourced evidence grounding."""

import difflib
from typing import Any, Type, get_args, get_origin
from pydantic import BaseModel, Field, create_model

from doc2json.models.result import Evidence, FieldGrounding


# Maximum evidence quotes per field in full mode
MAX_EVIDENCES_PER_FIELD = 5

# Minimum similarity ratio for fuzzy matching
FUZZY_THRESHOLD = 0.6

EVIDENCE_DESCRIPTION = "Verbatim quote from the source text (under 200 chars). Copy exactly, do not paraphrase."


def build_grounded_schema(
    schema: Type[BaseModel], mode: str = "basic"
) -> Type[BaseModel]:
    """Build a wrapper schema that adds _evidence fields alongside each data field.

    Args:
        schema: The user's Pydantic schema class
        mode: "basic" (one evidence per top-level field) or
              "full" (evidence per leaf in nested types)

    Returns:
        A new Pydantic model class with evidence fields interleaved
    """
    fields = {}

    for name, field_info in schema.model_fields.items():
        annotation = field_info.annotation

        if mode == "full" and _is_list_of_basemodel(annotation):
            # Wrap the inner model too
            inner_model = _get_list_inner_model(annotation)
            grounded_inner = build_grounded_schema(inner_model, mode="full")
            fields[name] = (list[grounded_inner], field_info)
        else:
            # Keep original field as-is
            fields[name] = (annotation, field_info)
            # Add evidence field right after
            fields[f"{name}_evidence"] = (
                str,
                Field(description=EVIDENCE_DESCRIPTION),
            )

    return create_model(
        f"Grounded{schema.__name__}",
        **fields,
    )


def extract_evidences(
    grounded_instance: BaseModel, mode: str = "basic"
) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """Strip evidence fields from a grounded extraction, returning clean data and evidences.

    Args:
        grounded_instance: Instance of the grounded wrapper schema
        mode: "basic" or "full"

    Returns:
        Tuple of (clean_data_dict, evidences_dict)
        - clean_data_dict: The extraction data without evidence fields
        - evidences_dict: Mapping of field_name -> list of evidence quotes
          For nested fields in full mode, keys use dot notation: "subtopics.0.title"
    """
    data = grounded_instance.model_dump(mode="json")
    clean = {}
    evidences = {}

    for key, value in data.items():
        if key.endswith("_evidence"):
            field_name = key[: -len("_evidence")]
            evidences[field_name] = [value] if value else []
        elif isinstance(value, list) and mode == "full":
            # Check if list items have evidence fields
            clean_items = []
            for i, item in enumerate(value):
                if isinstance(item, dict):
                    clean_item = {}
                    for k, v in item.items():
                        if k.endswith("_evidence"):
                            fname = k[: -len("_evidence")]
                            evidences[f"{key}.{i}.{fname}"] = [v] if v else []
                        else:
                            clean_item[k] = v
                    clean_items.append(clean_item)
                else:
                    clean_items.append(item)
            clean[key] = clean_items
        else:
            clean[key] = value

    return clean, evidences


def _is_list_of_basemodel(annotation: Any) -> bool:
    """Check if annotation is list[SomeBaseModel]."""
    origin = get_origin(annotation)
    if origin is not list:
        return False
    args = get_args(annotation)
    if not args:
        return False
    try:
        return isinstance(args[0], type) and issubclass(args[0], BaseModel)
    except TypeError:
        return False


def _get_list_inner_model(annotation: Any) -> Type[BaseModel]:
    """Get the BaseModel type from list[SomeBaseModel]."""
    return get_args(annotation)[0]


def align_evidences(
    evidences: dict[str, list[str]],
    source_text: str,
) -> dict[str, list[Evidence]]:
    """Align evidence quotes to character positions in the source text.

    For each evidence quote:
    1. Try exact substring match (fast path)
    2. Fall back to fuzzy matching with difflib.SequenceMatcher
    3. If below threshold, mark as "failed"

    Args:
        evidences: Mapping of field_name -> list of quote strings
        source_text: The original document text

    Returns:
        Mapping of field_name -> list of Evidence with alignment info
    """
    result = {}

    for field_name, quotes in evidences.items():
        aligned = []
        for quote in quotes:
            if not quote:
                continue
            evidence = _align_single(quote, source_text)
            aligned.append(evidence)
        result[field_name] = aligned

    return result


def _align_single(quote: str, source_text: str) -> Evidence:
    """Align a single quote to the source text."""
    # Try exact match first
    idx = source_text.find(quote)
    if idx >= 0:
        return Evidence(
            quote=quote,
            char_start=idx,
            char_end=idx + len(quote),
            alignment="exact",
        )

    # Fuzzy match: slide a window over source text
    quote_len = len(quote)
    if quote_len == 0 or len(source_text) == 0:
        return Evidence(quote=quote, alignment="failed")

    best_ratio = 0.0
    best_start = 0
    best_end = 0

    # Use a window slightly larger than the quote to allow for length differences
    window_min = max(1, int(quote_len * 0.7))
    window_max = min(len(source_text), int(quote_len * 1.5))
    step = max(1, quote_len // 10)  # Step size for sliding window

    for window_size in (quote_len, window_min, window_max):
        for start in range(0, len(source_text) - window_size + 1, step):
            end = start + window_size
            candidate = source_text[start:end]
            ratio = difflib.SequenceMatcher(None, quote, candidate).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_start = start
                best_end = end

    if best_ratio >= FUZZY_THRESHOLD:
        return Evidence(
            quote=quote,
            char_start=best_start,
            char_end=best_end,
            alignment="fuzzy",
        )

    return Evidence(quote=quote, alignment="failed")


def build_grounding(
    evidences: dict[str, list[str]],
    source_text: str,
    mode: str,
) -> "Grounding":
    """Build a complete Grounding object from raw evidences and source text.

    Args:
        evidences: Mapping of field_name -> list of quote strings
        source_text: The original document text
        mode: "basic" or "full"

    Returns:
        Grounding model instance
    """
    from doc2json.models.result import Grounding

    aligned = align_evidences(evidences, source_text)
    fields = {}
    for field_name, evidence_list in aligned.items():
        if evidence_list:
            fields[field_name] = FieldGrounding(evidences=evidence_list)

    return Grounding(mode=mode, fields=fields)
