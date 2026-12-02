from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator, model_serializer


QUESTION_OPTION_COUNT = 5


class Output(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class MaterialSpecificity(Output):
    state: Literal["missing", "outline", "partial", "specific"]
    emotion_confirmed: bool | None = Field(default=None, description="Independently check whether the supplied sources express the CREATOR'S own feeling, attitude, value or wish, then or now. A direct state in an action clause or a simple wish to keep a moment is sufficient. Other people's feelings or wishes, actions alone or music instructions alone do not confirm the creator's feeling. Never infer it from the reviewer label. Judge specificity separately.")

    @model_serializer(mode="wrap")
    def legacy_shape(self, handler):
        value = handler(self)
        if self.emotion_confirmed is None:
            value.pop("emotion_confirmed", None)
        return value


class InterviewQuestion(Output):
    option_kind: Literal["experience", "preference", "guidance"] = Field(default="guidance", description="experience for concrete possible experiences: choosing one explicitly confirms it as the author's own account. preference for feelings or musical wishes. New questions must not use guidance; that value only reads old recall-topic questions. Unselected options are never facts.")
    title: str = Field(min_length=1, max_length=160, description="One concrete unanswered question addressed to the CREATOR answering, never to the song recipient. Do not presuppose events, gender or motives absent from their answers; the occasion is a gift context, not a reported experience. If next_focus is music_expectations, ask how the future song should sound. Never request a declined detail.")
    help: str = Field(max_length=240, description="Empty unless one short additional sentence helps answer this question. No repeated title or extra question.")
    options: list[Annotated[str, Field(min_length=1, max_length=160)]] = Field(min_length=QUESTION_OPTION_COUNT, max_length=QUESTION_OPTION_COUNT, description="Exactly 5 distinct concise statements answering the same question, NOT questions or recall-topic labels. First-person I means the CREATOR, not the recipient. For experience, give concrete possible contents or interactions that DIRECTLY answer the title, consistent with known facts. A question about ingredients needs named ingredients, not categories or unrelated actions. Candidates become confirmed only when selected. Do not contradict declined topics, infer identities or gender, or assume romance, trauma or sacrifice. For preference, give distinct emotional or musical preferences without adding past actions, sensory experiences or the recipient's private feelings. Do not infer sensory abilities. Use complete words and spaces, not fragments cut to the length limit. No 'other/free text' filler; the UI always has a text box.")

    @model_validator(mode="after")
    def usable_options(self):
        if not self.title.strip() or any(not x.strip() for x in self.options) or len(set(self.options)) != len(self.options):
            raise ValueError("invalid interview options")
        return self


class Evidence(Output):
    text: str = Field(min_length=1, max_length=400)
    quote: str = Field(min_length=1, max_length=1000, description="One exact continuous substring of this answer's selected option or written text. Never omit words, paraphrase, or stitch fragments with added ellipses. For moments, one key sentence is enough; the quote need not repeat every detail of the summary.")
    answer_id: int = Field(ge=1, le=12)


class EmotionEvidence(Evidence):
    basis: Literal["stated", "inferred", "unspecified"] = Field(default="unspecified", description="stated: the creator explicitly expresses a feeling, attitude, value or wish, then or now; selected expression preferences also count. A simple wish to keep this moment is enough without a deeper reason. A directly described personal state inside an action clause also counts as stated: it needs neither an I-feel sentence nor a current wish or song purpose. Do not call a stated past feeling inferred merely because it accompanies an action. inferred: the reviewer is deriving the creator's feeling from actions, outcomes, another person's feelings or wishes, a relationship label or a technical music instruction. Inferred items do not establish the creator's emotional intent. Classify this quoted claim, preserving whose feeling or wish it actually is.")

    @model_serializer(mode="wrap")
    def legacy_shape(self, handler):
        value = handler(self)
        if self.basis == "unspecified":
            value.pop("basis", None)
        return value


class SceneEvidence(Evidence):
    source_kind: Literal["author", "reference", "unspecified"] = Field(default="unspecified", description="The author's declared use of THIS quoted scene or detail, not historical truth. author = presented as their own primary experience, memory, dream or explicitly imagined personal scene; reference = a quoted/story scene offered as a reference; unspecified = unclear. Mixed scenes in one answer must be separate items. Do not infer this from famous names, first-person words inside a quotation, or answer position. Interpret the latest source choice together with the author's actual framing.")


class InterviewReview(Output):
    source_mode: Literal["adopt", "own", "combine"] | None = Field(default=None, description="Interpret the latest free-text answer to the fixed source-choice question. adopt = use the reference scene; own = use the author's primary scene; combine = use both. Return null when there is no such answer, it is unclear, or a button already gives the choice. Do not infer a choice from names or story content alone.")
    emotion: list[EmotionEvidence] = Field(max_length=3)
    details: list[SceneEvidence] = Field(max_length=6, description="Describe the actual particulars of HOW the event happened: method, interaction, object use/appearance, reported words, observation or reaction then. Connected particulars in one source sentence may share one item; the number of items is not the number of facts. When reference and author scenes are both supplied, retain each scene's actual particulars so either can be selected without asking again. Never fill a missing particular with a song wish. An activity name, participant relationship, generic praise or current wish alone is NOT a particular. Leave details empty if only the event category is known. Material sufficiency still requires at least two connected distinguishing particulars, judged separately from citation counts. No minimum story length.")
    moments: list[SceneEvidence] = Field(max_length=2, description="Summarize the actual episode that contains the details. Quote a key sentence from written text or a selected option marked confirmed_experience: choosing it confirms the experience, without requiring it to be typed again. Other recall-topic options do not report events. The author's written corrections override a selected candidate. Sharing a source with details is expected. When reference and own scenes are both supplied, preserve one of each with its declared source_kind, even if they share an answer.")
    music_expectations: list[Evidence] = Field(max_length=4, description="Only an explicitly stated musical preference or delegation to the system. A wish to thank someone or preserve a memory is NOT music guidance. Leave empty when none was stated; do not add words about sound or music to the author's meaning.")
    sufficient: bool = Field(description="Assess whether the author actually described HOW an event happened, not just named its activity and participants. Decide this before filling evidence labels; never split the activity, relationship and object names into two details to justify true. A short sentence with actual method, interaction or reaction can be enough. Music and expressed intention must also be present.")
    next_focus: Literal["emotion", "moments", "details", "music_expectations", "source_choice", "complete"] = Field(description="Use source_choice only when a supplied quoted/story scene could be adopted for the song or merely inspire the author's own experience, and the author's intention is unclear. Do not request firsthand proof. Once they choose the supplied scene, assess its provided details normally; never ask that choice again.")
    next_direction: str = Field(max_length=300, description="One still-unanswered point that the author permits discussing. Never request declined or already-given content. Empty when sufficient=true.")


class SummaryBoundaryPatch(Output):
    index: int = Field(ge=0, le=11)
    answer_id: int = Field(ge=1, le=12)
    quote: str = Field(min_length=1, max_length=1000, description="First copy the exact continuous author span that states the actual requirement, including its exceptions and strength.")
    text: str = Field(min_length=1, max_length=400, description="Faithful requirement in the interface language, written from the source quote. Correct the previous entry's mistaken scope or delegation; do not defend its wording. Keep it unchanged if already faithful.")


class InterviewBoundaryRepair(Output):
    patches: list[SummaryBoundaryPatch] = Field(max_length=12, description="Rebuild only the requested invalid boundary entries from author sources, exactly once per index. Repair both citation and translated scope where necessary. Return an empty list if any target has no corresponding author requirement; never substitute an unrelated instruction.")


class SummaryCitation(Output):
    quote: str = Field(min_length=1, max_length=1000, description="One exact continuous author span stating a creative requirement, retaining its strength, exceptions and scope.")
    answer_id: int = Field(ge=1, le=12)


class InterviewSummary(Output):
    composition: Literal["complete"] | None = None
    reason: str = Field(min_length=1, max_length=3000, description="The COMPLETE first-person song brief in the requested interface language. Include the actual scene, distinguishing details, explicitly stated intention, music wishes and genuine creative requirements exactly once. Retain original names and author-required verbatim wording. Do not add a motive, action, gender, result or restriction the author did not supply.")
    boundaries: list[Evidence | SummaryCitation] = Field(default_factory=list, max_length=12, description="Cite ALL explicit creative requirements and scope distinctions from the author sources, including music choices and prohibitions. These are source citations only: put their faithful meaning once in reason, never a second translation here. Do not turn story facts or conversation controls into song requirements. Empty when none were stated.")

    @model_serializer(mode="wrap")
    def legacy_shape(self, handler):
        value = handler(self)
        if self.composition is None:
            value.pop("composition", None)
        return value

    @model_validator(mode="after")
    def nonempty_reason(self):
        expected = SummaryCitation if self.composition == "complete" else Evidence
        if any(type(item) is not expected for item in self.boundaries):
            raise ValueError("invalid summary composition")
        if not any(char.isalpha() for char in self.reason):
            raise ValueError("empty interview summary")
        return self


class SummaryCheckCitation(Output):
    answer_id: int = Field(ge=1, le=12)
    quote: str = Field(min_length=1, max_length=2000)


class SummaryFinding(Output):
    kind: Literal["added_claim", "changed_claim", "scope", "missing_requirement", "language_error", "source_use"]
    draft_quote: str = Field(max_length=1800)
    source_quotes: list[SummaryCheckCitation] = Field(min_length=1, max_length=4)
    note: str = Field(min_length=1, max_length=350)


class InterviewSummaryCheck(Output):
    findings: list[SummaryFinding] = Field(max_length=6)
    acceptable: bool

    @model_validator(mode="after")
    def consistent_verdict(self):
        if self.acceptable == bool(self.findings):
            raise ValueError("inconsistent_summary_check")
        return self


SCHEMAS = {"interview_question": InterviewQuestion, "interview_review": InterviewReview,
           "interview_summary": InterviewSummary, "interview_material": MaterialSpecificity,
           "interview_summary_check": InterviewSummaryCheck}
