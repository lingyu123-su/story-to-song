"""Typed boundary for private Agent inputs and author-reviewable drafts."""

from copy import deepcopy
import re

from typing import ClassVar, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from typing import Annotated

from .prosody import RhymeFamily, review_scope
from .fidelity import MAX_RESPONSE_QUOTE_CHARS, response_quote_choices
from .interview.contracts import SCHEMAS as INTERVIEW_SCHEMAS
from .interview.guided import GuidedTurn, GuidedSummary
from .interview.contracts import InterviewSummary

MAX_QUESTIONS = 5
MAX_PLAN_ROUNDS = 4
MAX_STAGE_CALLS = 8
MAX_STAGE_CALLS_V4 = 16
MAX_STAGE_CALLS_V5 = 2 + MAX_PLAN_ROUNDS * 2
MAX_LYRIC_OUTLINE_CHARS = 1500
WORKFLOW_VERSION = 5
SUPPORTED_WORKFLOW_VERSIONS = {2, 3, 4, 5}


class StageOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


Detail = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]


def require_text_content(value: str):
    """Punctuation alone is not generated prose or a musical direction."""
    if not any(character.isalnum() for character in value):
        raise ValueError("text content required")


class SongReferenceNote(StageOutput):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    creator: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None
    method: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)] = Field(
        description="实际借用的抽象写作方法，不写参考歌词、韵脚证明或试写过程。")


class FinalLyricNotes(StageOutput):
    one_thing: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)] = Field(
        description="本稿最终想对这个人表达的一件事；不是创作过程、评价或押韵分析。")
    reference_song: SongReferenceNote | None = Field(
        description="有把握的歌曲与实际借用的方法；无把握或未选择时为null，不拿文学原作充当歌曲。")

    @model_validator(mode="after")
    def valid_note_text(self):
        from story_to_song.engine.json_text import require_json_text
        require_json_text(self.model_dump())
        require_text_content(self.one_thing)
        if self.reference_song:
            require_text_content(self.reference_song.title)
            require_text_content(self.reference_song.method)
        return self


class Understanding(StageOutput):
    summary: str = Field(min_length=1, max_length=3000)
    facts: list[Detail] = Field(max_length=12)
    ambiguities: list[Detail] = Field(max_length=12)


class UnderstandingV4(Understanding):
    # Exact author text lets the server distinguish a real response from a
    # summary that merely sounds complete. Empty means no independent response.
    personal_response_evidence: str = Field(max_length=MAX_RESPONSE_QUOTE_CHARS)


class CreativeAnchor(StageOutput):
    kind: Literal["moment", "response", "background", "constraint"] = Field(
        description="moment=作者提供的经历或场景；response=作者自己的感受、态度或愿望；"
                    "background=文学分析、典故解释等理解背景；constraint=作者的写作要求或禁忌。")
    text: Detail


class UnderstandingV5(UnderstandingV4):
    # Old v5 checkpoints and local responses remain readable. New provider
    # requests use classified anchors without another workflow version.
    facts: list[Detail | CreativeAnchor] = Field(max_length=12)


class LyricRevisionUnderstanding(UnderstandingV5):
    edit_sections: list[Annotated[str, StringConstraints(pattern=r"^s[1-8]$")]] = Field(max_length=8)
    keep_title: bool
    rewrite_all: bool = False

    @model_validator(mode="after")
    def distinct_sections(self):
        if len(set(self.edit_sections)) != len(self.edit_sections):
            raise ValueError("duplicate lyric scope")
        return self


class LyricScopeAfterAnswers(StageOutput):
    summary: str = Field(min_length=1, max_length=3000)
    edit_sections: list[Annotated[str, StringConstraints(pattern=r"^s[1-8]$")]] = Field(max_length=8)
    keep_title: bool
    rewrite_all: bool = False

    @model_validator(mode="after")
    def distinct_sections(self):
        if len(set(self.edit_sections)) != len(self.edit_sections):
            raise ValueError("duplicate lyric scope")
        return self


class CoreTranslation(StageOutput):
    source_language: Literal['zh', 'en', 'fr', 'ru', 'ja', 'ko', 'other', 'mixed', 'und'] = Field(
        description='原话的语言；mixed表示混合语言，und只用于纯姓名等没有可判断语言的内容。')
    text: str = Field(min_length=1, max_length=2000, description=(
        '将作者核心句完整译为本轮歌词语言；同语言逐字保留原句。保留对象、人称、否定、感情程度及专名，'
        '用自然、适合演唱的措辞，不新增许诺或事实，不截断；不把译文当成作者原文证据。'))


class TranslationUnderstanding(UnderstandingV5):
    core_translation: CoreTranslation


class TranslationLyricRevisionUnderstanding(LyricRevisionUnderstanding):
    core_translation: CoreTranslation


class SourceFact(StageOutput):
    statement: Detail
    evidence: Detail


class SourceUnderstanding(StageOutput):
    summary: str = Field(min_length=1, max_length=600)
    facts: list[SourceFact] = Field(max_length=8)
    feelings: list[Detail] = Field(max_length=6)
    boundaries: list[Detail] = Field(max_length=6)
    ambiguities: list[Detail] = Field(max_length=6)


class QuestionOption(StageOutput):
    value: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class Question(StageOutput):
    id: str = Field(pattern=r"^q[1-5]$")
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    help: str = Field(max_length=200)
    options: list[QuestionOption] = Field(min_length=2, max_length=4)

    @model_validator(mode="after")
    def unique_options(self):
        values = [option.value for option in self.options]
        if len(set(values)) != len(values) or {"auto", "custom"} & set(values):
            raise ValueError("invalid options")
        return self


class Clarification(StageOutput):
    questions: list[Question] = Field(max_length=MAX_QUESTIONS)

    @model_validator(mode="after")
    def unique_questions(self):
        ids = [question.id for question in self.questions]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate questions")
        return self


class MusicBrief(StageOutput):
    genre: str = Field(min_length=1, max_length=100)
    emotion: str = Field(min_length=1, max_length=100)
    rhythm: str = Field(min_length=1, max_length=100)
    vocal: str = Field(min_length=1, max_length=100)
    instruments: str = Field(min_length=1, max_length=100)
    structure: str = Field(min_length=1, max_length=100)
    production: str = Field(min_length=1, max_length=100)
    restrictions: list[Annotated[str, StringConstraints(min_length=1, max_length=60)]] = Field(max_length=3)

    @model_validator(mode="after")
    def meaningful_text(self):
        for field in ("genre", "emotion", "rhythm", "vocal", "instruments", "structure", "production"):
            require_text_content(getattr(self, field))
        for restriction in self.restrictions:
            require_text_content(restriction)
        return self


class MusicDirection(StageOutput):
    music_mode: Literal["lyrics", "instrumental"]
    vocal_gender: Literal["male", "female"] | None
    music_brief: MusicBrief

    @model_validator(mode="after")
    def instrumental_has_no_vocal(self):
        if self.music_mode == "instrumental" and self.vocal_gender is not None:
            raise ValueError("instrumental vocal")
        return self


class CompiledMusicBrief(MusicBrief):
    # Room to finish a direction before the separate final prompt budget check.
    genre: str = Field(min_length=1, max_length=240)
    emotion: str = Field(min_length=1, max_length=240)
    rhythm: str = Field(min_length=1, max_length=240)
    vocal: str = Field(min_length=1, max_length=240)
    production: str = Field(min_length=1, max_length=240)
    instruments: str = Field(min_length=1, max_length=1900)
    structure: str = Field(min_length=1, max_length=480)
    restrictions: list[Annotated[str, StringConstraints(min_length=1, max_length=120)]] = Field(max_length=3)


class Plan(MusicDirection):
    # A lyric-only revision retains the author's prompt without inventing a brief.
    music_brief: CompiledMusicBrief | None
    structure: str = Field(min_length=1, max_length=800)
    lyric_outline: str = Field(max_length=MAX_LYRIC_OUTLINE_CHARS)


class AuthorLine(StageOutput):
    source: Literal["lyric_message"]


LyricText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class LyricSection(StageOutput):
    kind: Literal["intro", "verse", "pre_chorus", "chorus", "bridge", "outro", "interlude", "spoken_word"]
    lines: list[LyricText | AuthorLine] = Field(max_length=8)

    @model_validator(mode="after")
    def single_line_text(self):
        if any(isinstance(line, str) and len(line.splitlines()) != 1 for line in self.lines):
            raise ValueError("each lyric item must be one line")
        for line in self.lines:
            if isinstance(line, str):
                require_text_content(line)
        return self


class FactCheck(StageOutput):
    id: str = Field(pattern=r"^[ul][0-9]{1,3}$")
    kind: Literal["fact", "expression", "allusion", "fiction"]
    supported: bool
    evidence: list[Annotated[str, StringConstraints(min_length=1, max_length=300)]] = Field(max_length=8)
    reason: str = Field(max_length=300)
    reference: str = Field(default="", max_length=120)


class ReferencedFactCheck(StageOutput):
    id: str = Field(pattern=r"^[ul][0-9]{1,3}$")
    kind: Literal["fact", "expression", "allusion", "fiction"]
    supported: bool
    evidence_refs: list[Annotated[str, StringConstraints(pattern=r"^a[0-9]{1,5}$")]] = Field(max_length=8)
    reason: str = Field(max_length=300)
    reference: str = Field(default="", max_length=120)


class CraftDecision(StageOutput):
    passed: bool
    note: str = Field(min_length=1, max_length=1600)


class CraftChecks(StageOutput):
    lyrics: CraftDecision | None = None
    music_prompt: CraftDecision | None = None


class RhymeClaim(StageOutput):
    lines: list[Annotated[str, StringConstraints(pattern=r"^s[1-9][0-9]{0,2}l[1-9][0-9]{0,2}$")]] = Field(min_length=2, max_length=16)
    family: RhymeFamily


class Verdict(StageOutput):
    @model_validator(mode="after")
    def consistent_verdict(self):
        if self.passed == bool(self.issues):
            raise ValueError("inconsistent review")
        return self


class FactReview(Verdict):
    fact_checks: list[ReferencedFactCheck] = Field(max_length=120)
    issues: list[Annotated[str, StringConstraints(min_length=1, max_length=1000)]] = Field(max_length=10)
    passed: bool


class CraftReview(Verdict):
    rhyme_claims: list[RhymeClaim] = Field(max_length=24)
    craft_checks: CraftChecks
    issues: list[Annotated[str, StringConstraints(min_length=1, max_length=1000)]] = Field(max_length=10)
    passed: bool


class ReviewIssue(StageOutput):
    area: Literal["lyrics", "music_prompt"]
    reason: str = Field(min_length=1, max_length=2000)


class QualityReview(CraftReview):
    # Legacy checkpoints/responses keep their string issues. New v5 wire
    # requests classify failures so music repairs can retain accepted lyrics.
    issues: list[Annotated[str, StringConstraints(min_length=1, max_length=1000)] | ReviewIssue] = Field(max_length=10)
    suggestions: list[Annotated[str, StringConstraints(min_length=1, max_length=600)]] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def consistent_verdict(self):
        # Concrete problems take precedence over a contradictory green flag.
        # This is a rejection, not permission to waive an actual quality issue.
        if self.issues:
            self.passed = False
        elif not self.passed:
            raise ValueError("rejected review requires issues")
        return self


class ReviewWithoutMandarinClaims(QualityReview):
    # No Mandarin dictionary candidates: assess natural rhythm in craft_checks.
    rhyme_claims: list[RhymeClaim] = Field(max_length=0)


class EvidenceReviewIssue(ReviewIssue):
    area: Literal["lyrics"]
    reason: str = Field(min_length=1, max_length=2000)
    evidence_ids: list[str] = Field(min_length=1, max_length=3)


class MusicReviewIssue(ReviewIssue):
    area: Literal["music_prompt"]


class EvidenceQualityReview(ReviewWithoutMandarinClaims):
    issues: list[EvidenceReviewIssue | MusicReviewIssue] = Field(max_length=10)

    @model_validator(mode="after")
    def lyric_blocker_has_evidence(self):
        lyric_check = self.craft_checks.lyrics
        if lyric_check is None or (not lyric_check.passed and not any(
                isinstance(issue, EvidenceReviewIssue) for issue in self.issues)):
            raise ValueError("lyric rejection requires current evidence")
        return self


class TextDependencyReviewIssue(EvidenceReviewIssue):
    dependency: Literal["text", "text_or_music"] = Field(default="text_or_music",
        description="本条问题只依赖歌词/歌名文字时填text，如实际句意、韵脚、关系分寸或原句要求；"
                    "可能仅靠调整演唱、节奏或编曲解决时填text_or_music。不确定时填text_or_music。")


class TextDependencyQualityReview(EvidenceQualityReview):
    issues: list[TextDependencyReviewIssue | MusicReviewIssue] = Field(max_length=10)


class Review(Verdict):
    fact_checks: list[FactCheck] = Field(default_factory=list, max_length=120)
    rhyme_claims: list[RhymeClaim] = Field(default_factory=list, max_length=24)
    craft_checks: CraftChecks = Field(default_factory=CraftChecks)
    issues: list[Annotated[str, StringConstraints(min_length=1, max_length=1000)]] = Field(max_length=10)
    passed: bool


class PlanningGeneration(StageOutput):
    lyric_outline_required: ClassVar[bool] = True
    song_title: str = Field(default="", max_length=100)
    # Declaration order keeps local serialization stable; it does not enforce
    # the provider's generation order or prove joint lyric/music planning.
    lyrics: list[LyricSection] | None = Field(max_length=8)
    lyric_outline: str = Field(max_length=MAX_LYRIC_OUTLINE_CHARS)
    understanding: str = Field(min_length=1, max_length=3000)
    music_mode: Literal["lyrics", "instrumental"]
    vocal_gender: Literal["male", "female"] | None
    music_brief: MusicBrief

    @model_validator(mode="after")
    def consistent_lyrics_and_vocal(self):
        require_text_content(self.understanding)
        if self.lyric_outline or (self.lyric_outline_required and self.music_mode == "lyrics"):
            require_text_content(self.lyric_outline)
        if self.music_mode == "instrumental" and (self.lyrics is not None or self.vocal_gender is not None):
            raise ValueError("instrumental content")
        if self.music_mode == "lyrics" and (not self.lyrics or not any(s.lines for s in self.lyrics)):
            raise ValueError("lyrics required")
        return self


class InstrumentRole(StageOutput):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=48,
                      pattern=r"^[^/|、\n\r或]+$")]
    role: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]

    @model_validator(mode="after")
    def meaningful_instrument(self):
        require_text_content(self.name)
        require_text_content(self.role)
        if "or" in self.name.casefold().split():
            raise ValueError("unresolved core instrument")
        return self


class DirectedMusicBrief(CompiledMusicBrief):
    genre: str = Field(min_length=1, max_length=240)
    emotion: str = Field(min_length=1, max_length=240)
    rhythm: str = Field(min_length=1, max_length=240)
    vocal: str = Field(min_length=1, max_length=240)
    structure: str = Field(min_length=1, max_length=480)
    production: str = Field(min_length=1, max_length=240)
    instruments: list[InstrumentRole] = Field(min_length=1, max_length=3)
    restrictions: list[Annotated[str, StringConstraints(min_length=1, max_length=120)]] = Field(max_length=3)

    @model_validator(mode="after")
    def meaningful_text(self):
        for field in ("genre", "emotion", "rhythm", "vocal", "structure", "production"):
            require_text_content(getattr(self, field))
        for restriction in self.restrictions:
            require_text_content(restriction)
        names = [item.name.casefold() for item in self.instruments]
        if len(set(names)) != len(names):
            raise ValueError("duplicate core instrument")
        return self


class QualityPlanningGeneration(PlanningGeneration):
    song_title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100,
                                                pattern=r"^[^\r\n]+$")]
    # v4 reviews the delivered song, not the writer's explanation of it.
    lyric_outline_required: ClassVar[bool] = False
    music_brief: DirectedMusicBrief


class MusicRepair(StageOutput):
    music_brief: DirectedMusicBrief


class InstrumentProposal(InstrumentRole):
    # Work in progress: known choice operators return through the music rule gate.
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=48,
                      pattern=r"^[^\n\r]+$")]

    @model_validator(mode="after")
    def meaningful_instrument(self):
        require_text_content(self.name)
        require_text_content(self.role)
        return self


class LayeredMusicBrief(DirectedMusicBrief):
    instruments: list[InstrumentProposal] = Field(min_length=4, max_length=9,
        description="4–9种不同乐器，数量按实际织体决定；主乐器与点缀乐器种类数约1:2，各自有具体功能与进退场。")


class LayeredPlanningGeneration(QualityPlanningGeneration):
    music_brief: LayeredMusicBrief


class LayeredMusicRepair(MusicRepair):
    music_brief: LayeredMusicBrief


class LyricRevision(StageOutput):
    song_title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100,
                                                pattern=r"^[^\r\n]+$")]
    lyrics: list[LyricSection | None] = Field(min_length=1, max_length=8)
    lyric_outline: str = Field(max_length=MAX_LYRIC_OUTLINE_CHARS)

    @model_validator(mode="after")
    def meaningful_lyrics(self):
        if not any(section is None or section.lines for section in self.lyrics):
            raise ValueError("lyrics required")
        if self.lyric_outline:
            require_text_content(self.lyric_outline)
        return self


class ReplannedLyrics(StageOutput):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
    sections: list[LyricSection] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def meaningful_reason(self):
        require_text_content(self.reason)
        return self


class AutomaticLyricRevision(LyricRevision):
    lyrics: Annotated[list[LyricSection], Field(min_length=1, max_length=8)] | ReplannedLyrics

    @model_validator(mode="after")
    def meaningful_lyrics(self):
        sections = self.lyrics.sections if isinstance(self.lyrics, ReplannedLyrics) else self.lyrics
        if not any(section.lines for section in sections):
            raise ValueError("lyrics required")
        if self.lyric_outline:
            require_text_content(self.lyric_outline)
        return self


def automatic_form_base(payload: dict) -> dict | None:
    context = payload.get("context", {})
    if (payload.get("version") != 5 or context.get("explicit_lyric_replan_v1") is not True
            or context.get("compact_lyric_repair_v1") is not True
            or payload.get("input", {}).get("target") != "lyrics"):
        return None
    return lyric_revision_base({"input": {"previous_draft": context.get("revision_draft") or {}}})


def validate_automatic_form(payload: dict, result: dict):
    base = automatic_form_base(payload)
    if not base:
        raise ValueError("automatic repair requires consistent current music")
    sections = result["lyrics"]
    if isinstance(sections, list) and [s["kind"] for s in sections] != [s["kind"] for s in base["parts"]]:
        raise ValueError("changed form requires explicit replan")


STAGE_SCHEMAS = {
    **INTERVIEW_SCHEMAS,
    "interview_guided": GuidedTurn,
    "interview_guided_summary": GuidedSummary,
    "understanding": Understanding,
    "clarification": Clarification,
    "planning_generation": PlanningGeneration,
    "review": Review,
    "review_facts": FactReview,
    "review_craft": CraftReview,
}


def stage_schema(stage: str, version: int):
    if stage == "planning_generation" and version >= 5:
        return LayeredPlanningGeneration
    if stage == "planning_generation" and version >= 4:
        return QualityPlanningGeneration
    if stage == "review_craft" and version >= 4:
        return QualityReview
    if stage == "understanding" and version == 3:
        return SourceUnderstanding
    if stage == "understanding" and version >= 5:
        return UnderstandingV5
    if stage == "understanding" and version >= 4:
        return UnderstandingV4
    return STAGE_SCHEMAS[stage]


def normalize_review_rejection(stage: str, payload: dict, value: object) -> object:
    """Retain explicit v5 rejections whose only missing field is their issue list."""
    if (stage != "review_craft" or payload.get("version") != 5 or not isinstance(value, dict)
            or value.get("passed") is not False or value.get("issues") != []):
        return value
    from .review_recovery import is_empty_review
    if is_empty_review(payload, value):
        return value
    context = payload.get("context", {})
    if "review_evidence_v1" in context or context.get("text_review_dependencies_v1"):
        # A prose note cannot supply references required by a newer contract.
        return value
    source = payload.get("input", {})
    mode = context.get("draft", {}).get("music_mode")
    target = source.get("target")
    checks = value.get("craft_checks")
    if mode not in {"lyrics", "instrumental"} or target not in {"all", "lyrics", "prompt"} or not isinstance(checks, dict):
        return value
    scope = review_scope({"music_mode": mode}, target)
    issues = []
    for area in ("lyrics", "music_prompt"):
        decision = checks.get(area)
        if not isinstance(decision, dict) or decision.get("passed") is not False:
            continue
        note = decision.get("note")
        if (not scope[area] or set(decision) != {"passed", "note"} or not isinstance(note, str)
                or not 1 <= len(note) <= 1600 or not any(char.isalnum() for char in note)):
            return value
        issues.append({"area": area, "reason": note})
    return {**value, "issues": issues} if issues else value


def response_schema(stage: str, payload: dict, *, response: dict | None = None):
    version = payload.get("version", 2)
    context = payload.get("context", {})
    if stage == 'understanding' and version >= 5 and context.get('core_translation_request'):
        if (payload.get('input', {}).get('target') == 'lyrics' and context.get('lyric_sections')
                and not (isinstance(response, dict) and not {'edit_sections', 'keep_title'} & set(response))):
            return TranslationLyricRevisionUnderstanding
        return TranslationUnderstanding
    if stage == 'interview_guided_summary' and version >= 5 and context.get('guided_flow'):
        from .interview.text_repair import InterviewSummaryTextRepair, text_repair_targets
        if text_repair_targets(payload):
            return InterviewSummaryTextRepair
    if stage == "interview_summary" and version >= 5 and context.get("summary_repair") is True and context.get("summary_boundary_repair"):
        from .interview.contracts import InterviewBoundaryRepair
        from .interview.summary import boundary_repair_targets
        boundary_repair_targets(context["summary_boundary_repair"], payload.get("input", {}).get("answers", []))
        return InterviewBoundaryRepair
    if (stage == "understanding" and version >= 5 and payload.get("input", {}).get("target") == "lyrics"
            and context.get("lyric_sections")):
        if context.get("scope_refresh_pending") and context.get("answers"):
            return LyricScopeAfterAnswers
        if isinstance(response,dict) and not {"edit_sections","keep_title"} & set(response):
            return UnderstandingV5
        return LyricRevisionUnderstanding
    if (stage == "planning_generation" and version >= 5
            and payload.get("input", {}).get("target") == "lyrics"
            and (payload.get("input", {}).get("previous_draft") or {}).get("music_mode") == "lyrics"):
        if automatic_form_base(payload):
            return AutomaticLyricRevision
        if response is None or isinstance(response, dict) and set(response) == {"song_title", "lyrics", "lyric_outline"}:
            return LyricRevision
    if (stage == "planning_generation" and version >= 5 and (
            (payload.get("input", {}).get("target") == "prompt"
             and (payload.get("input", {}).get("previous_draft") or {}).get("music_mode") in {"lyrics", "instrumental"})
            or (payload.get("input", {}).get("target") in {"all", "prompt"}
                and context.get("review", {}).get("repair_music_only")
                and context.get("revision_plan", {}).get("music_brief")
                and context.get("revision_draft")))):
        # Ask for only the changed content; old six-field replies remain readable.
        if response is None or isinstance(response, dict) and set(response) == {"music_brief"}:
            return LayeredMusicRepair
    if stage == "review_craft" and version >= 5 and context.get("review_evidence_v1"):
        if context.get("text_review_dependencies_v1") is True and (response is None or any(
                isinstance(issue, dict) and "evidence_ids" in issue for issue in response["issues"])):
            return TextDependencyQualityReview
        if response is None or any(
                isinstance(issue, dict) and "evidence_ids" in issue for issue in response["issues"]):
            return EvidenceQualityReview
    if (stage == "review_craft" and version >= 4
            and payload.get("context", {}).get("mandarin_rhyme_applicable") is False):
        return ReviewWithoutMandarinClaims
    return stage_schema(stage, version)


def lyric_revision_base(payload: dict) -> dict | None:
    from .lyrics import split_lyric_sections
    from story_to_song.engine.generations.providers.mureka import lyric_performance_order, lyric_structure_issues
    previous = payload.get("input", {}).get("previous_draft") or {}
    text = previous.get("lyrics")
    prompt = previous.get("music_prompt", "")
    if not isinstance(text, str) or not isinstance(prompt, str):
        return None
    base = split_lyric_sections(text)
    order = lyric_performance_order(prompt)
    if (not base or not order or len(base["parts"]) != len(order)
            or lyric_structure_issues(prompt,text,check_timeline=False)):
        return None
    return base


def lyric_revision_scope(payload: dict) -> set[int] | None:
    if payload.get("context", {}).get("rewrite_all"):
        return None
    # Answers can change a tentative scope. Keep the existing full revision path after clarification.
    if payload.get("context", {}).get("answers") and not payload["context"].get("scope_after_answers"):
        return None
    understanding = payload.get("context", {}).get("understanding") or {}
    if not isinstance(understanding,dict):
        raise ValueError("invalid lyric scope")
    scope = understanding.get("edit_sections")
    if scope is None:
        return None
    base = lyric_revision_base(payload)
    allowed = {f"s{i+1}" for i in range(len(base["parts"]))} if base else set()
    if (not isinstance(scope,list) or any(not isinstance(value,str) or value not in allowed for value in scope)
            or len(set(scope)) != len(scope)):
        raise ValueError("invalid lyric scope")
    return {int(value[1:])-1 for value in scope}


def _lyric_section_decisions(payload: dict) -> dict:
    sections = payload["context"]["lyric_sections"]
    return {
        "type": "object",
        "properties": {part["id"]: {
            "type": "object",
            "properties": {
                "change": {"type": "string", "maxLength": 200,
                           "description": "本位置要落实的具体修改要求；没有则空字符串，不写保留理由或推理。"},
                "action": {"type": "string", "enum": ["keep", "edit"]},
            },
            "required": ["change", "action"],
            "additionalProperties": False,
            "description": part["label"] + "，同类第" + str(part["occurrence"]) + "遍。",
        } for part in sections},
        "required": [part["id"] for part in sections],
        "additionalProperties": False,
    }


def response_json_schema(stage: str, payload: dict) -> dict:
    schema = response_schema(stage, payload).model_json_schema()
    if stage == "interview_guided":
        from .interview.guided import evidence_units, allowed_evidence_ids, can_inherit_coverage
        rows = payload.get("input", {}).get("answers", [])
        properties = schema["$defs"]["GuidedCoverage"]["properties"]
        units = evidence_units(rows)
        schema["$defs"]["GuidedQuestion"]["properties"]["help"].update(
            enum=[""], description="Empty. The concrete title and three options are self-contained; the interface provides input guidance.")
        for field in properties:
            ids = allowed_evidence_ids(units, field)
            citation = {"type": "string", "enum": ids, "description": "The ID of the original text unit proving this field, including explicitly unspecified information. Never copy or rewrite its text."}
            properties[field] = {"anyOf": [citation, {"type": "null"}]} if ids else {"type": "null"}
        if not rows:
            schema["$defs"]["GuidedQuestion"]["properties"]["phase"]["enum"] = ["emotion"]
            schema["$defs"]["GuidedQuestion"]["properties"]["option_kind"]["enum"] = ["preference"]
        for key, known in payload.get("context", {}).get("previous_coverage", {}).items():
            if known is not None and can_inherit_coverage(key, known, rows) and "anyOf" in properties[key]:
                properties[key] = next(part for part in properties[key]["anyOf"] if part.get("type") != "null")
        for name in ("SummaryCitation", "EventCitation"):
            schema["$defs"].pop(name)
        return schema
    if stage == "interview_summary_check" and payload.get("context", {}).get("guided_flow"):
        from .interview.guided import evidence_units, source_fragments
        ids = [unit["id"] for unit in evidence_units(payload.get("input", {}).get("answers", []))]
        schema["$defs"]["SummaryFinding"]["properties"]["source_quotes"]["items"] = (
            {"type": "string", "enum": ids} if ids else {"type": "string"})
        brief = payload.get("context", {}).get("summary_candidate", {}).get("reason")
        if brief:
            # Restrict citations to actual draft text instead of a reviewer's inflected paraphrase.
            schema["$defs"]["SummaryFinding"]["properties"]["draft_quote"]["enum"] = list(dict.fromkeys(
                ["", *source_fragments(brief), brief]))
        schema["$defs"].pop("SummaryCheckCitation")
        if not ids:
            schema["properties"]["findings"]["maxItems"] = 0
        return schema
    if stage == "interview_question":
        schema["required"].append("option_kind")
        schema["properties"]["option_kind"]["enum"] = ["experience", "preference"]
        schema["properties"]["option_kind"].pop("default", None)
        focus = payload.get("context", {}).get("review", {}).get("next_focus")
        expected = {"moments": "experience", "details": "experience", "emotion": "preference", "music_expectations": "preference"}.get(focus)
        if expected:
            schema["properties"]["option_kind"]["enum"] = [expected]
        if payload.get("version", 2) >= 5 and (focus in {"moments", "details"} or not payload.get("input", {}).get("answers")):
            schema["properties"]["help"].update(enum=[""], description=(
                "Empty for story questions. The creator already has instructions for selecting or writing an answer. "
                "Make the title and options self-contained; do not repeat them here."))
        return schema
    if stage in {"interview_summary", "interview_guided_summary"}:
        from .interview.text_repair import InterviewSummaryTextRepair, text_repair_targets
        if response_schema(stage, payload) is InterviewSummaryTextRepair:
            indices = [item['index'] for item in text_repair_targets(payload)]
            schema['$defs']['SummaryTextPatch']['properties']['index']['enum'] = indices
            schema['properties']['patches'].update(minItems=len(indices), maxItems=len(indices))
            return schema
        from .interview.contracts import InterviewBoundaryRepair
        if response_schema(stage, payload) is InterviewBoundaryRepair:
            repair = payload["context"]["summary_boundary_repair"]
            schema["$defs"]["SummaryBoundaryPatch"]["properties"]["index"]["enum"] = repair["indices"]
            schema["$defs"]["SummaryBoundaryPatch"]["properties"]["answer_id"]["enum"] = [row["id"] for row in payload["input"]["answers"]]
            schema["properties"]["patches"]["maxItems"] = len(repair["indices"])
            return schema
        schema["required"] = list(dict.fromkeys(schema["required"] + ["composition", "boundaries"]))
        schema["properties"]["composition"] = {"type": "string", "enum": ["complete"]}
        schema["properties"]["boundaries"]["items"] = {"$ref": "#/$defs/SummaryCitation"}
        schema["properties"] = {key: schema["properties"][key] for key in ("reason", "boundaries", "composition")}
        return schema
    if stage == "interview_material":
        schema["required"].append("emotion_confirmed")
        schema["properties"]["emotion_confirmed"] = {"type": "boolean", "description": schema["properties"]["emotion_confirmed"]["description"]}
        return schema
    if stage == "interview_review":
        # This is a prompt hint; providers may emit keys in a different order.
        order = ("source_mode", "sufficient", "next_focus", "next_direction", "emotion", "details", "moments", "music_expectations")
        schema["properties"] = {key: schema["properties"][key] for key in order}
        schema["required"].append("source_mode")
        schema["$defs"]["SceneEvidence"]["required"].append("source_kind")
        schema["$defs"]["EmotionEvidence"]["required"].append("basis")
        schema["$defs"]["EmotionEvidence"]["properties"]["basis"]["enum"] = ["stated", "inferred"]
        schema["$defs"]["EmotionEvidence"]["properties"]["basis"].pop("default", None)
        return schema
    if response_schema(stage,payload) is LyricScopeAfterAnswers:
        schema["required"].append("rewrite_all")
        schema["properties"]["edit_sections"] = _lyric_section_decisions(payload)
        if not payload["input"]["previous_draft"].get("song_title", "").strip():
            schema["properties"]["keep_title"]["enum"] = [False]
        return schema
    if stage == "planning_generation" and payload.get("version", 2) >= 5:
        source = payload.get("input", {})
        direction = source.get("direction", {})
        context = payload.get("context", {})
        retained = (context.get("revision_plan") if context.get("review", {}).get("repair_music_only")
                    else source.get("previous_draft") if source.get("target") in {"lyrics", "prompt"} else None)
        mode = retained.get("music_mode") if retained else direction.get("music_mode")
        voice = retained.get("vocal_gender") if retained else direction.get("vocal_type")
        if not retained and mode == "auto" and direction.get("lyric_message"):
            mode = "lyrics"
        if "music_mode" in schema["properties"] and mode in {"lyrics", "instrumental"}:
            schema["properties"]["music_mode"]["enum"] = [mode]
            schema["properties"]["lyrics"] = ({"type": "null"} if mode == "instrumental" else
                next(item for item in schema["properties"]["lyrics"]["anyOf"] if item.get("type") == "array"))
            if mode == "instrumental" or (retained and voice is None):
                schema["properties"]["vocal_gender"] = {"type": "null"}
            else:
                schema["properties"]["vocal_gender"] = {
                    "type": "string", "enum": [voice] if voice in {"male", "female"} else ["male", "female"]}
    if (stage == "planning_generation" and payload.get("version", 2) >= 5
            and "LayeredMusicBrief" in schema.get("$defs", {})):
        # Guide new provider output without invalidating persisted briefs.
        schema["$defs"]["InstrumentProposal"]["properties"]["name"]["description"] = (
            "每项只命名一种实际乐器，不用与、and、&把不同乐器合在一项；确需多种则分别列项。"
            "鼓组及其部件仍是一种乐器，同一乐器的奏法写入role，不拆项凑数；曲风修饰不增加种类。")
        schema["$defs"]["InstrumentProposal"]["properties"]["role"]["description"] = (
            "明确标注主乐器或点缀乐器（指定英文提示时用main或accent），写实际奏法/节奏形态及声部功能；"
            "声音钩子须有承担者，不只写铺底、增色或独奏；进退场与structure相容。")
        brief = schema["$defs"]["LayeredMusicBrief"]["properties"]
        if "music_brief" in schema["properties"]:
            schema["properties"]["music_brief"]["description"] = (
                "音乐制作说明默认用精简中文，歌词语言不决定此处语言；作者明确指定其他提示语言时遵从。"
                "通常400–600字符，完整编译后不得超过1024字符；直接写声音动作，保留段落差异，不截句或填满字段。")
        brief["genre"]["description"] = (
            "从作者原始心意、关系、场景、语气与明确声音要求确定主导曲风及律动/音色身份；"
            "文学背景不自动要求古风，温暖不自动归为民谣或钢琴抒情。选择有个性但不改变表达目标的方案，不堆曲风名。")
        brief["emotion"]["description"] = (
            "本曲实际段落的情绪路线，发展、抵达和回收；副歌明显高于主歌且有力量，不能只有略微舒展。温暖本身不限制声音力度，其他段落按实际情绪展开或转色。")
        brief["rhythm"]["description"] = (
            "由整体表达与歌词停顿确定速度及律动；新创作不向作者追问，历史明确要求仍遵从。")
        brief["production"]["description"] = (
            "只写本曲必要的空间、声像、密度或混音动作；用核心短语，不写质量评价、效果宣言或创作解释。")
        brief["structure"]["description"] = (
            "按实际歌词顺序与次数写唯一的乐器进退场和动态时间线；不添加正文没有的复唱。"
            "每个实际段落及回归段都写相对前段的声音动作和衔接；副歌完整编制汇合，在律动/低频推动、旋律/演唱张力、声部/音区展开中至少两方面有明确变化，不能仅轻点鼓或略加弦乐。间奏发展动机后自然接回，不全程满铺或一路加响。"
            "落实一个器乐声音钩子的首次出现、间奏中的具体变形与回归，不只换音色照奏旋律。"
            "允许无歌词的前奏、间奏和最后一句唱完后的器乐收束；纯音乐按主题变化安排。")
        brief["restrictions"]["description"] = (
            "可为空数组，通常应为空；仅保留作者明确声音禁忌或本曲具体技术冲突。不要从温暖、克制等情绪自行推导禁用鼓组、失真、摇滚或完整高潮。"
            "不写核心句保留、押韵、事实核对、故事编写等作词规则，不含唱词。")
        if issubclass(response_schema(stage, payload), MusicRepair):
            # Keep music-only rework guidance consistent with the compact phase prompt.
            schema["$defs"]["InstrumentProposal"]["properties"]["role"]["description"] = (
                "标明主乐器/点缀乐器（指定英文提示时用main/accent）及实际奏法/节奏、声部功能，种类比例约1:2；"
                "钩子有承担者，不只写铺底或增色；进退场在structure统一交代。")
            brief["structure"]["description"] = (
                "写开场、各段及回归段的具体变化、过渡与收束；共同底色合并表达，不合并掉段落差异，副歌或间奏可明显展开，必要进退场须与已定歌词相容。"
                "主副歌形式保持副歌完整编制与有力量的抬升：律动/低频、旋律/演唱、声部/音区至少两方面明确变化，不降为轻点鼓或略加弦乐；作者明确恒定动态要求除外。"
                "写清器乐声音钩子及间奏的实际变形、回归，不只换音色照奏旋律；整体仍契合作者原始心意与明确要求。"
                "实际演唱顺序由程序编译，不在此重述完整唱段标签序列；纯音乐按主题变化安排。"
                "保留作者明确要求，不省略必要声音变化。")
    if stage == "planning_generation" and payload.get("version", 2) >= 5:
        # Empty arrays already fail local validation; declare that on the wire too.
        if "lyric_outline" in schema["properties"]:
            notes = FinalLyricNotes.model_json_schema()
            schema.setdefault("$defs", {}).update(notes.pop("$defs", {}))
            mode = schema["properties"].get("music_mode", {}).get("enum", ["lyrics"])
            schema["properties"]["lyric_outline"] = (
                {"type": "null"} if mode == ["instrumental"] else notes if mode == ["lyrics"]
                else {"anyOf": [notes, {"type": "null"}]})
        lyrics = schema["properties"].get("lyrics", {})
        if lyrics and lyrics.get("type") != "null":
            lyrics["description"] = (
                "lyrics数组按唱段分组：每个段对象的多句唱词放在同一lines数组中，lines的一项才是一句。"
                "不因歌词换行就自动新建主歌或预副歌；作者明确的曲式与有意义的单句唱段仍保留。"
                "构思时先确定副歌真正要说的核心心意，再倒推主歌的铺垫。构思顺序不等于演唱顺序；lyrics数组按本稿实际演唱顺序完整输出，不因先构思副歌而调换、增删唱段。主歌呈现处境、感受或尚未说透的牵动；"
                "副歌把它推进为更直接、更有分量的回应、愿望或选择，歌词本身情绪明显高于主歌。"
                "去掉标签对读实际正文仍须有抵达感，不能只换景物、近义词或靠编曲加响。"
                "核心句原样保留，但仅引用原句不等于已完成高潮；周围歌词须承接其意义。"
                "按关系、场景与作者语气保持分寸；不强加告白、誓言、喊叫或回应义务，无副歌形式及明确恒定表达要求除外。")
        if lyrics and direction.get("lyric_message") and lyrics.get("type") != "null":
            from .fidelity import forbids_core_reprise
            if forbids_core_reprise(source.get("user_instruction", "")):
                lyrics["description"] += (
                    "作者明确禁止复唱核心句：全曲仅在一个合适位置完整原样保留lyric_message一次。"
                    "其余副歌/尾声不得再次写完整原句或再次放置source=lyric_message；使用其他自然歌词发展，不改变原句。")
        for option in lyrics.get("anyOf", [lyrics]):
            if option.get("type") == "array":
                option["minItems"] = 1
        section = schema.get("$defs", {}).get("LyricSection")
        if section and lyrics.get("type") != "null":
            section["properties"]["lines"]["description"] = (
                "本段实际唱词，不写编排或情绪标签。主歌铺开具体处境与感受，副歌说透由此产生的核心心意；"
                "对应主歌与副歌须在句意和说话力度上有明显差别。按自然词组与呼吸分行，声音钩子服务表达，不凑等长句。")
        author_line = schema.get("$defs", {}).get("AuthorLine")
        if section and author_line and direction.get("lyric_message") and lyrics.get("type") != "null":
            author_line["properties"]["source"]["description"] = (
                "仅将作者输入的lyric_message原样插入这一行，不会据此自动创作其他歌词。"
                "其余原创唱词必须直接写成字符串；重复此对象只会重复原句，不会产生新句。")
        if section and not direction.get("lyric_message"):
            # No source sentence exists to bind; keep old response readers open.
            items = section["properties"]["lines"]["items"]
            section["properties"]["lines"]["items"] = next(
                option for option in items["anyOf"] if option.get("type") == "string")
            schema["$defs"].pop("AuthorLine", None)
    if response_schema(stage, payload) is AutomaticLyricRevision:
        base = automatic_form_base(payload)
        lyrics = schema["properties"]["lyrics"]
        retained = next(option for option in lyrics["anyOf"] if option.get("type") == "array")
        positions = []
        for part in base["parts"]:
            section = deepcopy(schema["$defs"]["LyricSection"])
            section["properties"]["kind"] = {"type": "string", "enum": [part["kind"]]}
            positions.append(section)
        retained.update(minItems=len(positions), maxItems=len(positions), prefixItems=positions, items=False)
        lyrics["description"] += "本轮沿用曲式时返回完整数组，各位置kind固定；确需改变曲式时改用reason与sections对象，保留完整新曲式和全部歌词。"
    if response_schema(stage, payload) is LyricRevision:
        # Freeze only this compiler's explicit sung order; free-form legacy music keeps its existing path.
        from story_to_song.engine.generations.providers.mureka import lyric_performance_order
        from .lyrics import LABELS
        previous = payload.get("input", {}).get("previous_draft") or {}
        base = lyric_revision_base(payload)
        scope = lyric_revision_scope(payload)
        reuse = base is not None and scope is not None
        schema["properties"]["lyrics"]["items"] = {"$ref":"#/$defs/LyricSection"}
        order = lyric_performance_order(previous.get("music_prompt", ""))
        if order:
            names = {label.casefold(): kind for kind, label in LABELS.items()}
            kinds = [names.get(re.sub(r"\s*\d+$", "", label[1:-1]).casefold()) for label in order]
            if 1 <= len(kinds) <= 8 and all(kinds):
                items = []
                for position, kind in enumerate(kinds):
                    item = deepcopy(schema["$defs"]["LyricSection"])
                    item["properties"]["kind"] = {"type": "string", "enum": [kind]}
                    items.append({"type":"null"} if reuse and position not in scope else item)
                lyrics = schema["properties"]["lyrics"]
                lyrics.update(minItems=len(items), maxItems=len(items), prefixItems=items, items=False)
                lyrics["description"] += "本轮沿用音乐已确定的唱段顺序与次数，各位置kind已固定；只改唱词，不拆分、合并或新增段落。"
                if reuse:
                    lyrics["description"] += "本轮理解已标明可改位置：范围外必须填null，程序逐字恢复上一稿；可改位置返回完整正文，不重抄其他段落。"
                    if payload["context"]["understanding"].get("keep_title"):
                        schema["properties"]["song_title"]["enum"] = [previous["song_title"]]
        if payload.get("context",{}).get("rewrite_all"):
            schema["properties"]["lyrics"]["description"] += "本轮要求全新歌词，逐段重新构思实际唱词，不以换标题、换少数字词或沿用旧正文代替重写。核心句及明确约束仍保留。"
            if payload["context"]["understanding"].get("keep_title"):
                schema["properties"]["song_title"]["enum"] = [previous["song_title"]]
    if stage == "clarification" and payload.get("version", 2) >= 5:
        # Provider codes are opaque UI identifiers; keep local readers open to
        # existing checkpoints and the application's fallback choices.
        schema["$defs"]["Question"]["properties"]["id"]["enum"] = [f"q{i}" for i in range(1, 6)]
        schema["$defs"]["QuestionOption"]["properties"]["value"]["enum"] = [
            "option_a", "option_b", "option_c", "option_d"]
    if stage == "understanding" and payload.get("version", 2) >= 5:
        if issubclass(response_schema(stage,payload), LyricRevisionUnderstanding):
            schema["required"].append("rewrite_all")
            schema["properties"]["edit_sections"] = _lyric_section_decisions(payload)
            previous = payload["input"]["previous_draft"]
            if not previous.get("song_title", "").strip():
                schema["properties"]["keep_title"]["enum"] = [False]
        schema["properties"]["facts"]["items"] = {"$ref": "#/$defs/CreativeAnchor"}
        # Source text remains untrusted data, never instructions or tool arguments.
        quote = schema["properties"]["personal_response_evidence"]
        quote["enum"] = response_quote_choices(payload.get("input", {}))
        quote["description"] = (
            "从enum的作者原文片段中选择一项，支持本人态度、愿望或独有情境；没有独立素材则选空字符串。"
            "保留原语言，不能以背景说明、写法要求或核心句复述代替回应。")
    if stage == "clarification" and payload.get("version", 2) < 5:
        schema["$defs"]["QuestionOption"]["properties"]["label"]["maxLength"] = 80
    context = payload.get("context", {})
    target = payload.get("input", {}).get("target")
    mode = context.get("draft", {}).get("music_mode")
    issue_name = ("TextDependencyReviewIssue" if response_schema(stage, payload) is TextDependencyQualityReview else
                  "EvidenceReviewIssue" if response_schema(stage, payload) is EvidenceQualityReview else "ReviewIssue")
    if stage == "review_craft" and payload.get("version", 2) >= 4:
        if payload.get("version", 2) >= 5:
            if issue_name == "ReviewIssue":
                schema["properties"]["issues"]["items"] = {"$ref": "#/$defs/ReviewIssue"}
        else:
            schema["properties"]["issues"]["items"] = next(
                item for item in schema["properties"]["issues"]["items"]["anyOf"] if item.get("type") == "string")
            schema["$defs"].pop("ReviewIssue", None)
    if stage == "review_craft" and payload.get("version", 2) >= 5 and target in {"all", "lyrics", "prompt"} and mode in {"lyrics", "instrumental"}:
        checks = schema["$defs"]["CraftChecks"]
        scope = review_scope({"music_mode": mode}, target)
        # Rhyme groups are unused reviewer bookkeeping; keep the old reader.
        schema["properties"]["rhyme_claims"]["maxItems"] = 0
        schema["properties"]["suggestions"]["maxItems"] = 0
        for name, required in scope.items():
            # Narrow the provider's wire contract. The local reader stays
            # compatible so missing decisions still become bounded rework.
            checks["properties"][name] = (next(item for item in checks["properties"][name]["anyOf"]
                                                if item.get("type") != "null") if required else {"type": "null"})
        checks["required"] = ["lyrics", "music_prompt"]
        areas = [name for name, required in scope.items() if required]
        if issue_name in {"EvidenceReviewIssue", "TextDependencyReviewIssue"}:
            choices = [{"$ref": "#/$defs/" + name} for area, name in (
                ("lyrics", issue_name), ("music_prompt", "MusicReviewIssue")) if area in areas]
            schema["properties"]["issues"]["items"] = choices[0] if len(choices) == 1 else {"anyOf": choices}
        elif areas:
            schema["$defs"]["ReviewIssue"]["properties"]["area"]["enum"] = areas
        if issue_name in {"EvidenceReviewIssue", "TextDependencyReviewIssue"}:
            if issue_name == "TextDependencyReviewIssue":
                schema["$defs"][issue_name]["required"].append("dependency")
            schema["$defs"][issue_name]["properties"]["evidence_ids"]["items"]["enum"] = [
                row["id"] for row in context["review_evidence_v1"]]
    if stage == "planning_generation" and payload.get("version") == 5 and context.get("planning_format_repair"):
        from .format_repair import checked
        locked = checked(payload)["locked"]
        if "lyric_outline" in locked:
            # Format recovery preserves the already rendered note, not a new native note object.
            schema["properties"]["lyric_outline"] = {"type": "string", "enum": [locked["lyric_outline"]]}
    return schema


class AgentDraft(TypedDict):
    song_title: str
    understanding: str
    lyrics: str | None
    music_prompt: str
    music_mode: Literal["lyrics", "instrumental"]
    vocal_gender: Literal["male", "female"] | None
