"""Dynamic schema wrapping for LLM-sourced evidence grounding."""

from typing import Any, Type, get_args, get_origin
from pydantic import BaseModel, Field, create_model


# Maximum evidence quotes per field in full mode
MAX_EVIDENCES_PER_FIELD = 5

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
