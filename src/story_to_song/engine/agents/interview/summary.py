"""Compose an editable brief from prose and source-backed creative requirements."""
import re
from copy import deepcopy
from collections import Counter
from .review import QUOTED_TEXT, evidence_signature, literal_quote, quote_position, quote_typography


_DRAFT_CORRECTION = re.compile(r"(?:\.{3}|…{1,2})\s*(?:no|non|нет|不对|不對|아니|いや|いいえ)\s*[:：]", re.IGNORECASE)


def _has_drafting_correction(text, answers):
    # An authored self-correction can be intentional, including when translated.
    return bool(_DRAFT_CORRECTION.search(text)) and not any(
        _DRAFT_CORRECTION.search(row.get(key, ""))
        for row in answers for key in ("text", "option"))


def summary_quote(quote, row):
    original = literal_quote(quote, row)
    if original is not None:
        return original
    candidate = quote_typography(re.sub(r"\s+", " ", quote.strip()))
    if not candidate:
        return None
    matches = []
    for key in ("option", "text"):
        source = row.get(key, "")
        pairs = [(match.start(), match.end()-1) for match in QUOTED_TEXT.finditer(quote_typography(source))
                 if any(char.isalpha() for char in match[2])]
        if not pairs:
            continue
        omitted = {position for pair in pairs for position in pair}
        spans = [match for match in re.finditer(r"\s+|\S", source) if match.start() not in omitted]
        folded = quote_typography("".join(" " if match[0].isspace() else match[0] for match in spans))
        position = quote_position(folded, candidate)
        if position < 0:
            continue
        # Restore only a unique span surrounding a complete pair, never join words or guess missing text.
        if (quote_position(folded[:position+len(candidate)-1], candidate) >= 0
                or quote_position(folded[position+1:], candidate) >= 0):
            return None
        start, end = spans[position].start(), spans[position+len(candidate)-1].end()
        if any(start < left < right < end for left, right in pairs):
            matches.append(source[start:end])
    return matches[0] if len(matches) == 1 else None


def _compose_reason(value):
    reason, notes, seen = value["reason"].strip(), [], set()
    if value.get("composition") == "complete":
        return reason
    for item in value.get("boundaries", []):
        text = item["text"].strip()
        signature = evidence_signature(text)
        if signature not in seen and text not in reason:
            notes.append(text)
            seen.add(signature)
    return reason + ("\n\n" + " ".join(notes) if notes else "")


def summary_reason(value, answers):
    sources = {row["id"]: row for row in answers}
    for item in value.get("boundaries", []):
        if (value.get("composition") != "complete" and not item["text"].strip()
                or summary_quote(item["quote"], sources.get(item["answer_id"], {})) is None):
            raise ValueError("invalid_summary_boundary")
    composed = _compose_reason(value)
    # The guided schema can end a valid JSON string at its character ceiling mid-sentence.
    if (value.get("composition") == "complete" and len(value["reason"]) == 1600
            and not re.search(r"[.!?。！？…][\"'”’」』）)]*$", composed)
            and not any(composed in row.get(key, "") for row in answers for key in ("text", "option"))):
        raise ValueError("truncated_interview_summary")
    if _has_drafting_correction(composed, answers):
        raise ValueError("draft_interview_summary")
    if has_generated_repetition(composed, answers, min_allowance=1 if value.get("composition") == "complete" else 2):
        raise ValueError("repeated_interview_summary")
    return composed


def summary_boundary_repair(value, answers):
    """Patch legacy entries; complete briefs rebuild atomically within the same repair limit."""
    if value.get("composition") == "complete":
        return None
    prose = _compose_reason(value)
    if (any(not item["text"].strip() for item in value.get("boundaries", []))
            or _has_drafting_correction(prose, answers) or has_generated_repetition(prose, answers)):
        return None
    sources = {row["id"]: row for row in answers}
    indices = [index for index, item in enumerate(value.get("boundaries", []))
               if summary_quote(item["quote"], sources.get(item["answer_id"], {})) is None]
    return {"summary": deepcopy(value), "indices": indices} if indices else None


def boundary_repair_targets(repair, answers):
    from .contracts import InterviewSummary
    if not isinstance(repair, dict) or set(repair) != {"summary", "indices"}:
        raise ValueError("invalid_summary_boundary_repair")
    value = InterviewSummary.model_validate(repair["summary"]).model_dump()
    expected = summary_boundary_repair(value, answers)
    if (not expected or not isinstance(repair["indices"], list)
            or any(type(index) is not int for index in repair["indices"])
            or repair["indices"] != expected["indices"]):
        raise ValueError("invalid_summary_boundary_repair")
    return [{"index": index, **value["boundaries"][index]} for index in expected["indices"]]


def apply_summary_boundary_repair(repair, reply, answers):
    from .contracts import InterviewBoundaryRepair
    reply = InterviewBoundaryRepair.model_validate(reply).model_dump()
    targets = boundary_repair_targets(repair, answers)
    indices = [item["index"] for item in reply["patches"]]
    if len(indices) != len(set(indices)) or set(indices) != {item["index"] for item in targets}:
        raise ValueError("invalid_summary_boundary_repair")
    value = deepcopy(repair["summary"])
    sources = {row["id"]: row for row in answers}
    for item in reply["patches"]:
        # Only invalid entries can change; prose and all other requirements stay intact.
        quote = summary_quote(item["quote"], sources.get(item["answer_id"], {}))
        if quote is None:
            raise ValueError("invalid_summary_boundary_repair")
        value["boundaries"][item["index"]] = {"answer_id": item["answer_id"], "quote": quote, "text": item["text"]}
    summary_reason(value, answers)
    return value


def has_generated_repetition(text, answers, *, min_allowance=2):
    def sentences(value):
        return [evidence_signature(part) for part in re.split(r"[.!?。！？\n]+", value)
                if sum(char.isalpha() for char in part) >= 8]

    sources = [row.get(key, "") for row in answers for key in ("text", "option")]
    authored = Counter(part for source in sources for part in sentences(source))
    # Preserve repetition supplied by the author, including translated repeated sentences.
    allowance = max(min_allowance, max(authored.values(), default=0))
    originals = [evidence_signature(source) for source in sources]
    return any(count > allowance and count > sum(source.count(part) for source in originals)
               for part, count in Counter(sentences(text)).items())
