"""Useful follow-ups grounded in confirmed answers, without a required coordinate checklist."""
import json
import re
from textwrap import wrap
from typing import Annotated, Literal
from pydantic import Field, model_validator
from .contracts import Output, InterviewQuestion, InterviewSummary, SummaryCitation, QUESTION_OPTION_COUNT

FLOW = "guided_v1"
PHASES = ("emotion", "portrait", "event", "event_detail", "time", "place", "people")
REQUIRED_FIELDS = ("emotion", "portrait", "event", "event_detail")
UNSPECIFIED_CHOICES = {
    "zh": {"time": "时间先不补充", "place": "地点先不补充", "people": "人物先不补充"},
    "en": {"time": "Leave the time unspecified for now.", "place": "Leave the setting unspecified for now.", "people": "Leave the participants unspecified for now."},
    "fr": {"time": "Laisser le moment non précisé pour l'instant.", "place": "Laisser le lieu non précisé pour l'instant.", "people": "Laisser les participants non précisés pour l'instant."},
    "ru": {"time": "Пока не уточнять время.", "place": "Пока не уточнять место.", "people": "Пока не уточнять участников."},
    "ja": {"time": "時期は今は書かない", "place": "場所は今は書かない", "people": "その場にいた人は今は書かない"},
    "ko": {"time": "시기는 지금은 적지 않을게요", "place": "장소는 지금은 적지 않을게요", "people": "누가 있었는지는 지금은 적지 않을게요"},
}


def coordinate_question(question, language):
    """A displayed abstention never adds a setting, time or person the author did not choose."""
    if question is None or question["phase"] not in {"time", "place", "people"}:
        return question
    choice = UNSPECIFIED_CHOICES.get(language, UNSPECIFIED_CHOICES["zh"])[question["phase"]]
    return {**question, "options": [*[option for option in question["options"] if option != choice][:QUESTION_OPTION_COUNT - 1], choice]}


def source_fragments(text):
    # Keep original characters, but do not cut ordinary words between citation IDs.
    return [chunk for sentence in re.findall(r"[^。！？!?\n]+[。！？!?]?|\n", text)
            for chunk in wrap(sentence, width=300, expand_tabs=False, replace_whitespace=False,
                              drop_whitespace=False, break_on_hyphens=False)
            if chunk.strip()]


def evidence_units(answers):
    return [{"id": f"a{row['id']}{field[0]}{index}", "answer_id": row["id"],
             "phase": row.get("_guided_phase", "seed"), "field": field, "text": fragment}
            for row in answers for field in ("text", "option")
            for index, fragment in enumerate(source_fragments(row.get(field, "")))]


def allowed_evidence_ids(units, field):
    return [unit["id"] for unit in units
            if (unit["field"] == "text" or unit["phase"] == field
                 or unit["phase"] == "event" and field in {"event", "event_detail", "time", "place", "people"})]


def can_inherit_coverage(field, citation, answers):
    row = next((row for row in answers if row["id"] == citation["answer_id"]), {})
    # Only a direct coordinate answer is fixed; interpretations of other prose remain revisable.
    return field not in {"time", "place", "people"} or row.get("_guided_phase") == field


def resolve_evidence_references(value, answers):
    """Resolve model-selected IDs only; never repair or guess a quotation."""
    if not isinstance(value, dict) or not isinstance(value.get("coverage"), dict):
        raise ValueError("invalid_guided_reference")
    units = evidence_units(answers)
    mapping = {unit["id"]: unit for unit in units}
    coverage = {}
    for field, reference in value["coverage"].items():
        if field not in PHASES or reference is not None and (
                not isinstance(reference, str) or reference not in allowed_evidence_ids(units, field)):
            raise ValueError("invalid_guided_reference")
        unit = mapping[reference] if reference is not None else None
        coverage[field] = {"answer_id": unit["answer_id"], "quote": unit["text"]} if unit else None
    return {**value, "coverage": coverage}


class GuidedQuestion(InterviewQuestion):
    option_kind: Literal["experience", "preference"]
    phase: Literal["emotion", "portrait", "event", "event_detail", "time", "place", "people"]
    options: list[Annotated[str, Field(min_length=1, max_length=160)]] = Field(min_length=QUESTION_OPTION_COUNT, max_length=QUESTION_OPTION_COUNT,
        description="Exactly five distinct concise concrete candidate answers that reduce recall effort. May propose plausible everyday scene details or character descriptions for confirmation; candidates are not facts until selected. Stay within the known relationship and scene, preserve supplied objects and roles, avoid contradictions or assumed occupations, trauma or major life events. I means the author. Use the interface language, preserving actual names and required exact quotations.")

    @model_validator(mode="before")
    @classmethod
    def normalize_metadata(cls, value):
        # The phase owns confirmation scope; redundant model metadata must not abort a valid question.
        if isinstance(value, dict) and value.get("phase") in PHASES:
            return {**value, "option_kind": "preference" if value["phase"] == "emotion" else "experience", "help": ""}
        return value


class EventCitation(SummaryCitation):
    pass


class GuidedCoverage(Output):
    emotion: SummaryCitation | None
    portrait: SummaryCitation | None
    event: EventCitation | None
    event_detail: EventCitation | None
    time: SummaryCitation | None
    place: SummaryCitation | None
    people: SummaryCitation | None


class GuidedTurn(Output):
    coverage: GuidedCoverage
    question: GuidedQuestion | None

    @model_validator(mode="before")
    @classmethod
    def omit_redundant_question(cls, value):
        if isinstance(value, dict) and isinstance(value.get("coverage"), dict) and all(value["coverage"].get(key) is not None for key in PHASES):
            value = {**value, "question": None}
        return value

    @model_validator(mode="after")
    def useful_gap(self):
        if self.question is None:
            if any(getattr(self.coverage, key) is None for key in REQUIRED_FIELDS):
                raise ValueError("incomplete_guided_material")
        elif getattr(self.coverage, self.question.phase) is not None:
            raise ValueError("answered_guided_phase")
        return self


def turn_repair_feedback(raw, answers):
    """Identify only a completed turn's structural contradiction, never repair its meaning."""
    try:
        value = resolve_evidence_references(json.loads(raw), answers)
        coverage = GuidedCoverage.model_validate(value['coverage']).model_dump()
        checked_coverage(coverage, answers)
        question = GuidedQuestion.model_validate(value['question']) if value.get('question') is not None else None
    except (ValueError, TypeError, KeyError):
        return None
    missing = [key for key in REQUIRED_FIELDS if coverage[key] is None]
    if question is None and missing:
        return {'kind': 'missing_required_material', 'missing_fields': missing}
    if question is not None and coverage[question.phase] is not None:
        return {'kind': 'question_targets_answered_field', 'answered_field': question.phase, 'missing_fields': missing}
    return None


def checked_coverage(value, answers):
    from .review import literal_quote
    sources = {row["id"]: row for row in answers}
    for key, item in value.items():
        if item is None:
            continue
        row = sources.get(item["answer_id"], {})
        # Options are confirmed only for the field they were offered to answer.
        source = {"text": row.get("text", ""),
                  "option": row.get("option", "") if row.get("_guided_phase") == key or row.get("_guided_phase") == "event" and key in {"event", "event_detail", "time", "place", "people"} else ""}
        quote = literal_quote(item["quote"], source)
        if quote is None:
            raise ValueError("invalid_guided_quote")
        item["quote"] = quote
    return value


class GuidedSummary(InterviewSummary):
    composition: Literal["complete"]
    reason: str = Field(min_length=1, max_length=1600, description="A concise FIRST-PERSON brief: I / 我 / je, never 'the creator' or 创作者. Explain my wish about the recipient, not addressed to the recipient. At most 3 short paragraphs, with no minimum length. Length follows distinct supplied information: a small memory needs only a few sentences. Preserve the confirmed portrait, event, intention, actual time/place/people or their uncertainty, and creative wishes once each. No repetition, greeting, source-status checklist or lyrical letter. Stop at a complete sentence; 1600 characters is a ceiling, never a target.")
