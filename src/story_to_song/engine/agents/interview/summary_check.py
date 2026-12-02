"""Validate literal review anchors; semantic judgment remains the model's responsibility."""
from .contracts import InterviewSummaryCheck
from .summary import summary_quote


def resolve_summary_references(value, answers):
    from .guided import evidence_units
    if not isinstance(value, dict) or not isinstance(value.get("findings"), list):
        raise ValueError("invalid_summary_reference")
    units = {unit["id"]: unit for unit in evidence_units(answers)}
    findings = []
    for item in value["findings"]:
        if not isinstance(item, dict) or not isinstance(item.get("source_quotes"), list):
            raise ValueError("invalid_summary_reference")
        citations = []
        for reference in item["source_quotes"]:
            if not isinstance(reference, str) or reference not in units:
                raise ValueError("invalid_summary_reference")
            unit = units[reference]
            citations.append({"answer_id": unit["answer_id"], "quote": unit["text"]})
        findings.append({**item, "source_quotes": citations})
    return {**value, "findings": findings}


def summary_findings(value, reason, answers):
    value = InterviewSummaryCheck.model_validate(value).model_dump()
    sources = {row["id"]: row for row in answers}
    findings = []
    for item in value["findings"]:
        span = item["draft_quote"]
        if span not in reason or not span and item["kind"] != "missing_requirement":
            raise ValueError("invalid_summary_check_anchor")
        citations = []
        for citation in item["source_quotes"]:
            quote = summary_quote(citation["quote"], sources.get(citation["answer_id"], {}))
            if quote is None:
                raise ValueError("invalid_summary_check_anchor")
            citations.append({"answer_id": citation["answer_id"], "quote": quote})
        # Free reviewer prose is neither author material nor a repair instruction.
        findings.append({"kind": item["kind"], "draft_quote": span, "source_quotes": citations})
    return findings
