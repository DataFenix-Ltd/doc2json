"""Generate standalone HTML review pages for extraction results."""

import html
import json
from typing import Any

# Color palette for field highlighting
FIELD_COLORS = [
    "#FBBF24", "#34D399", "#60A5FA", "#F87171", "#A78BFA",
    "#FB923C", "#2DD4BF", "#818CF8", "#FB7185", "#4ADE80",
]


def generate_review_html(
    records: list[dict[str, Any]],
    source_texts: dict[str, str],
    schema_name: str,
) -> str:
    """Generate a standalone HTML file for reviewing extraction results.

    Args:
        records: List of extraction result dicts (from JSONL)
        source_texts: Mapping of source_file name -> original document text
        schema_name: Name of the schema for the page title

    Returns:
        Complete HTML string
    """
    doc_sections = []
    for i, record in enumerate(records):
        source_file = record.get("_source_file", f"document_{i}")
        source_text = source_texts.get(source_file, "")
        grounding = record.get("_grounding")
        assessment = record.get("_assessment")

        # Extract user data fields (skip metadata fields)
        data_fields = {
            k: v for k, v in record.items()
            if not k.startswith("_")
        }

        # Build highlighted source text
        highlighted_text = _highlight_source(source_text, grounding, data_fields)

        # Build field list
        fields_html = _render_fields(data_fields, grounding)

        # Assessment badge
        assessment_html = ""
        if assessment:
            status = assessment.get("review_status", "unknown")
            badge_class = {
                "no_review_needed": "badge-green",
                "suggested_review": "badge-yellow",
                "needs_review": "badge-red",
            }.get(status, "badge-gray")
            notes = html.escape(assessment.get("review_notes", ""))
            assessment_html = f'<span class="badge {badge_class}">{status}</span>'
            if notes:
                assessment_html += f'<p class="review-notes">{notes}</p>'

        doc_sections.append(f"""
        <div class="document" id="doc-{i}">
            <h2>{html.escape(source_file)} {assessment_html}</h2>
            <div class="panels">
                <div class="panel source-panel">
                    <h3>Source Text</h3>
                    <pre class="source-text">{highlighted_text}</pre>
                </div>
                <div class="panel fields-panel">
                    <h3>Extracted Fields</h3>
                    {fields_html}
                </div>
            </div>
        </div>
        """)

    nav_items = "".join(
        f'<a href="#doc-{i}" class="nav-item">{html.escape(r.get("_source_file", f"doc_{i}"))}</a>'
        for i, r in enumerate(records)
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>doc2json Review: {html.escape(schema_name)}</title>
<style>
    * {{ margin: 0; padding: 0; box-sizing: border-box; }}
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #f8fafc; color: #1e293b; }}
    .header {{ background: #0f172a; color: white; padding: 1rem 2rem; }}
    .header h1 {{ font-size: 1.25rem; font-weight: 600; }}
    .header .meta {{ color: #94a3b8; font-size: 0.875rem; margin-top: 0.25rem; }}
    .nav {{ background: #1e293b; padding: 0.5rem 2rem; display: flex; gap: 0.5rem; overflow-x: auto; }}
    .nav-item {{ color: #94a3b8; text-decoration: none; padding: 0.375rem 0.75rem; border-radius: 0.375rem; font-size: 0.8rem; white-space: nowrap; }}
    .nav-item:hover {{ background: #334155; color: white; }}
    .document {{ padding: 1.5rem 2rem; border-bottom: 1px solid #e2e8f0; }}
    .document h2 {{ font-size: 1.1rem; margin-bottom: 1rem; display: flex; align-items: center; gap: 0.5rem; }}
    .panels {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1.5rem; }}
    .panel {{ background: white; border: 1px solid #e2e8f0; border-radius: 0.5rem; padding: 1rem; max-height: 600px; overflow-y: auto; }}
    .panel h3 {{ font-size: 0.875rem; font-weight: 600; color: #64748b; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 0.75rem; }}
    .source-text {{ white-space: pre-wrap; word-wrap: break-word; font-size: 0.8rem; line-height: 1.6; font-family: 'SF Mono', Monaco, 'Courier New', monospace; }}
    .grounded {{ padding: 1px 2px; border-radius: 2px; cursor: pointer; }}
    .grounded:hover {{ outline: 2px solid #0f172a; }}
    .field-row {{ padding: 0.5rem 0; border-bottom: 1px solid #f1f5f9; }}
    .field-row:last-child {{ border-bottom: none; }}
    .field-name {{ font-weight: 600; font-size: 0.8rem; color: #475569; }}
    .field-value {{ font-size: 0.85rem; margin-top: 0.25rem; }}
    .field-source {{ font-size: 0.7rem; color: #94a3b8; margin-top: 0.125rem; }}
    .badge {{ font-size: 0.7rem; padding: 0.125rem 0.5rem; border-radius: 1rem; font-weight: 600; }}
    .badge-green {{ background: #dcfce7; color: #166534; }}
    .badge-yellow {{ background: #fef9c3; color: #854d0e; }}
    .badge-red {{ background: #fee2e2; color: #991b1b; }}
    .badge-gray {{ background: #f1f5f9; color: #475569; }}
    .review-notes {{ font-size: 0.8rem; color: #64748b; margin-top: 0.5rem; font-style: italic; }}
    .color-dot {{ display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 4px; }}
    .evidence-quote {{ font-size: 0.75rem; color: #64748b; margin-top: 0.25rem; font-style: italic; }}
    .evidence-failed {{ color: #dc2626; }}
    .evidence-pos {{ font-size: 0.65rem; color: #94a3b8; }}
</style>
</head>
<body>
    <div class="header">
        <h1>doc2json Review</h1>
        <div class="meta">Schema: {html.escape(schema_name)} &middot; {len(records)} document(s)</div>
    </div>
    <div class="nav">{nav_items}</div>
    {"".join(doc_sections)}
</body>
</html>"""


def _highlight_source(
    text: str, grounding: dict | None, data_fields: dict
) -> str:
    """Apply color highlights to source text based on evidence grounding data."""
    if not grounding or not text:
        return html.escape(text)

    fields_info = grounding.get("fields", {})
    if not fields_info:
        return html.escape(text)

    # Collect all evidence spans with their field info
    intervals = []
    field_names = sorted(fields_info.keys())
    for idx, field_name in enumerate(field_names):
        info = fields_info[field_name]
        for evidence in info.get("evidences", []):
            char_start = evidence.get("char_start")
            char_end = evidence.get("char_end")
            if char_start is not None and char_end is not None:
                intervals.append((
                    char_start,
                    char_end,
                    field_name,
                    idx % len(FIELD_COLORS),
                ))

    if not intervals:
        return html.escape(text)

    intervals.sort(key=lambda x: x[0])

    result = []
    pos = 0
    for char_start, char_end, field_name, color_idx in intervals:
        start = max(char_start, pos)
        if start > pos:
            result.append(html.escape(text[pos:start]))
        if start < char_end:
            color = FIELD_COLORS[color_idx]
            highlighted = html.escape(text[start:char_end])
            result.append(
                f'<span class="grounded" style="background:{color}33;border-bottom:2px solid {color}" '
                f'title="{html.escape(field_name)}">{highlighted}</span>'
            )
        pos = max(pos, char_end)

    if pos < len(text):
        result.append(html.escape(text[pos:]))

    return "".join(result)


def _render_fields(data_fields: dict, grounding: dict | None) -> str:
    """Render extracted fields as HTML rows."""
    fields_info = grounding.get("fields", {}) if grounding else {}
    field_names = sorted(fields_info.keys()) if fields_info else []

    rows = []
    for name, value in data_fields.items():
        if isinstance(value, (list, dict)):
            value_str = html.escape(json.dumps(value, indent=2))
            value_html = f"<pre>{value_str}</pre>"
        else:
            value_html = html.escape(str(value)) if value is not None else "<em>null</em>"

        source_html = ""
        if name in fields_info:
            info = fields_info[name]
            evidences = info.get("evidences", [])
            color_idx = field_names.index(name) if name in field_names else 0
            color = FIELD_COLORS[color_idx % len(FIELD_COLORS)]

            evidence_parts = []
            for e in evidences:
                quote = html.escape(e.get("quote", ""))
                alignment = e.get("alignment", "none")
                if alignment == "failed":
                    evidence_parts.append(
                        f'<div class="evidence-quote evidence-failed">'
                        f'&ldquo;{quote}&rdquo; <em>(could not locate in source)</em></div>'
                    )
                else:
                    char_start = e.get("char_start", 0)
                    char_end = e.get("char_end", 0)
                    evidence_parts.append(
                        f'<div class="evidence-quote">'
                        f'<span class="color-dot" style="background:{color}"></span>'
                        f'&ldquo;{quote}&rdquo; '
                        f'<span class="evidence-pos">(chars {char_start:,}\u2013{char_end:,}, {alignment})</span>'
                        f'</div>'
                    )

            if evidence_parts:
                source_html = f'<div class="field-source">{"".join(evidence_parts)}</div>'

        rows.append(
            f'<div class="field-row">'
            f'<div class="field-name">{html.escape(name)}</div>'
            f'<div class="field-value">{value_html}</div>'
            f'{source_html}'
            f'</div>'
        )

    return "".join(rows)
