"""Validate private inputs and stage outputs at the isolated runtime boundary."""

from typing import Any
from story_to_song.engine.json_text import require_json_text

from story_to_song.engine.generations.model_runner import ModelRuntimeError, call_provider
from .contracts import AgentDraft, Plan, AutomaticLyricRevision, validate_automatic_form, STAGE_SCHEMAS, WORKFLOW_VERSION, SUPPORTED_WORKFLOW_VERSIONS, response_schema, response_json_schema, require_text_content
from .lyrics import render_lyrics, render_lyric_revision
from .music_prompt import (
    compile_music_prompt, relocate_backing_voices, _requested_music_language,
    MAX_MUSIC_PROMPT_CHARS, MAX_INTERNAL_MUSIC_PROMPT_CHARS,
)
from .context import lyric_language, stage_payload
from .inputs import select_personal_response_evidence, personal_response_question
from .fidelity import (check_factual_review, lyric_language_issues,
                       lyric_message_presence_issues, lyric_message_repetition_issues,
                       preserved_content_blocked, lyric_observations, resolve_fact_references)
from .prosody import check_craft_review, check_rhyme_claims, review_scope
from story_to_song.engine.creations.direction import DIRECTION_LABELS, validate_direction

MAX_INSTRUCTION_CHARS = 2_000
MAX_UNDERSTANDING_CHARS = 3_000
MAX_LYRICS_CHARS = 5_000
TARGETS = {"all", "lyrics", "prompt"}


class AgentProviderError(Exception):
    def __init__(self, code: str, uncertain: bool = False):
        self.code = code
        self.uncertain = uncertain
        super().__init__(code)


def _require_text(value: Any, *, field: str, max_length: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > max_length:
        raise ValueError(f"invalid {field}")
    return value.strip()


def _describe_direction(direction: dict[str, Any]) -> dict[str, str]:
    """Pass only validated fields, with option codes translated for the model."""
    validated = validate_direction(direction, allow_legacy=True)
    described = {"love_moment": validated["love_moment"]}
    described["lyric_message"] = validated["lyric_message"]
    if validated.get("relationship_custom"):
        described["relationship_custom"] = validated["relationship_custom"]
    described["recipient_name"] = validated["recipient_name"] or "未指定"
    for field, value in validated.items():
        if field in DIRECTION_LABELS:
            described[field] = DIRECTION_LABELS[field].get(value, "未指定") if value else "未指定"
    if validated["recipient"] == "self" and validated["intent"] is None:
        described["intent"] = "根据作者的瞬间与文字理解，不另要求选择心意类型"
    if validated.get("occasion_custom"):
        described["occasion"] = validated["occasion_custom"]
    return described


def _validate_request(
    direction: dict[str, Any],
    user_instruction: str,
    previous_draft: dict[str, Any] | None,
    target: str,
) -> dict[str, str]:
    if not isinstance(direction, dict) or target not in TARGETS:
        raise ValueError("invalid agent request")
    if not isinstance(user_instruction, str) or len(user_instruction) > MAX_INSTRUCTION_CHARS:
        raise ValueError("invalid instruction")
    if previous_draft is not None and not isinstance(previous_draft, dict):
        raise ValueError("invalid previous draft")
    if target != "all" and previous_draft is None:
        raise ValueError("previous draft required")
    if target != "all" and previous_draft is not None:
        _require_text(
            previous_draft.get("understanding"),
            field="previous understanding",
            max_length=MAX_UNDERSTANDING_CHARS,
        )
        if previous_draft.get("music_mode") not in {"lyrics", "instrumental"}:
            raise ValueError("invalid previous music mode")
        if previous_draft.get("vocal_gender") not in {None, "male", "female"}:
            raise ValueError("invalid previous vocal gender")
        if target == "lyrics":
            if previous_draft["music_mode"] != "lyrics":
                raise ValueError("lyrics target requires a lyric draft")
            _require_text(
                previous_draft.get("music_prompt"),
                field="previous music prompt",
                max_length=MAX_MUSIC_PROMPT_CHARS,
            )
        elif previous_draft.get("music_mode") == "lyrics":
            _require_text(
                previous_draft.get("lyrics"),
                field="previous lyrics",
                max_length=MAX_LYRICS_CHARS,
            )
    return _describe_direction(direction)


def _validate_draft(
    result: dict[str, Any],
    direction: dict[str, Any],
    previous_draft: dict[str, Any] | None,
    target: str,
    *, music_prompt_limit: int = MAX_MUSIC_PROMPT_CHARS,
) -> AgentDraft:
    song_title = result.get("song_title", "")
    if target == "prompt" and previous_draft is not None:
        song_title = previous_draft.get("song_title", "")
    if not isinstance(song_title, str) or len(song_title) > 100 or "\n" in song_title or "\r" in song_title:
        raise ValueError("invalid song title")
    understanding = _require_text(
        result.get("understanding"),
        field="understanding",
        max_length=MAX_UNDERSTANDING_CHARS,
    )
    music_prompt = _require_text(
        result.get("music_prompt"),
        field="music_prompt",
        max_length=music_prompt_limit,
    )
    lyrics = result.get("lyrics")
    preserve_settings = target != "all" and previous_draft is not None
    music_mode = None
    vocal_gender = None

    if target == "lyrics" and previous_draft is not None:
        understanding = _require_text(
            previous_draft.get("understanding"),
            field="previous understanding",
            max_length=MAX_UNDERSTANDING_CHARS,
        )
        # Internal lyric repair may retain overlong music; the final music gate still blocks delivery.
        music_prompt = _require_text(
            previous_draft.get("music_prompt"),
            field="previous music prompt",
            max_length=music_prompt_limit,
        )
        music_mode = previous_draft.get("music_mode")
        vocal_gender = previous_draft.get("vocal_gender")
    elif target == "prompt" and previous_draft is not None:
        understanding = _require_text(
            previous_draft.get("understanding"),
            field="previous understanding",
            max_length=MAX_UNDERSTANDING_CHARS,
        )
        lyrics = previous_draft.get("lyrics")
        music_mode = previous_draft.get("music_mode")
        vocal_gender = previous_draft.get("vocal_gender")

    selected_mode = direction.get("music_mode")
    if not preserve_settings and selected_mode in {"lyrics", "instrumental"}:
        music_mode = selected_mode
    elif music_mode is None or not preserve_settings:
        music_mode = result.get("music_mode")
    if music_mode not in {"lyrics", "instrumental"}:
        raise ValueError("invalid music mode")

    selected_vocal = direction.get("vocal_type")
    if not preserve_settings and selected_vocal in {"male", "female"}:
        vocal_gender = selected_vocal
    elif not preserve_settings:
        vocal_gender = result.get("vocal_gender")
    if vocal_gender not in {None, "male", "female"}:
        raise ValueError("invalid vocal gender")

    if music_mode == "instrumental":
        lyrics = None
        vocal_gender = None
    else:
        checked_lyrics = _require_text(lyrics, field="lyrics", max_length=MAX_LYRICS_CHARS)
        if not preserve_settings:
            lyrics = checked_lyrics
        if not preserve_settings and vocal_gender not in {"male", "female"}:
            raise ValueError("generated lyrics require a selected vocal")

    return {
        "song_title": song_title.strip(),
        "understanding": understanding,
        "lyrics": lyrics,
        "music_prompt": music_prompt,
        "music_mode": music_mode,
        "vocal_gender": vocal_gender,
    }


def prepare_input(
    direction: dict[str, Any],
    user_instruction: str = "",
    previous_draft: dict[str, Any] | None = None,
    target: str = "all",
    *, lyric_message_binding: dict | None = None, direct_to_planning: bool = False,
) -> dict:
    """Validate and snapshot author material before reserving any credit."""
    try:
        described_direction = _validate_request(direction, user_instruction, previous_draft, target)
    except (TypeError, ValueError) as exc:
        raise AgentProviderError("invalid_agent_request") from exc

    message = validate_direction(direction, allow_legacy=True)["lyric_message"]
    state = {
        "version": WORKFLOW_VERSION,
        "core_translation_v1": True,
        "compact_lyric_repair_v1": True,
        "explicit_lyric_replan_v1": True,
        "unchanged_lyric_recovery_v1": True,
        "early_quality_review_v1": True,
        "section_noop_guard_v1": True,
        "backing_voice_relocation_v1": True,
        "input": {
            "direction": validate_direction(direction, allow_legacy=True),
            "direction_labels": described_direction,
            "user_instruction": user_instruction,
            "previous_draft": previous_draft,
            "target": target,
        },
        "questions": [], "answers": [], "planning_round": 0,
    }
    if direct_to_planning:
        state["direct_to_planning"] = True
    if lyric_message_binding:
        from .core_translation import bind_translation
        try:
            bind_translation(state, lyric_message_binding)
        except (TypeError, ValueError, KeyError):
            # Changed source or target cannot reuse an earlier translation.
            pass
    if message and target == 'prompt' and lyric_message_presence_issues(
            previous_draft, state['input']['direction']['lyric_message']):
        raise AgentProviderError('required_lyric_message_missing')

    selected = state["input"]["direction"]
    if (target != "prompt" and (target == "lyrics" or selected.get("music_mode") == "lyrics"
            or selected.get("music_mode") == "auto" and message) and lyric_language(state) == "ko"):
        from .providers.siliconflow import KOREAN_REVIEW_MODEL_ID
        state["review_model_id"] = KOREAN_REVIEW_MODEL_ID
    return state


def execute_stage(stage: str, state: dict, *, on_preview=None, invoke=None) -> dict:
    if stage not in STAGE_SCHEMAS or state.get("version") not in SUPPORTED_WORKFLOW_VERSIONS:
        raise AgentProviderError("invalid_agent_request")
    if stage == "review_craft" and state["version"] == 3 and not state.get("fact_review", {}).get("passed"):
        raise AgentProviderError("invalid_agent_request")
    source = state["input"]
    payload = stage_payload(stage, state)
    provider = invoke or call_provider
    message = {"provider": "siliconflow", "operation": "agent_stage", "stage": stage, "payload": payload}
    if stage == "review_craft" and state["version"] >= 5 and "review_model_id" in state:
        from .providers.siliconflow import validate_review_model
        try:
            message["model_id"] = validate_review_model(state["review_model_id"])
        except ValueError as exc:
            raise AgentProviderError("invalid_agent_request") from exc
    try:
        response = provider(message, on_preview=on_preview) if on_preview is not None else provider(message)
    except ModelRuntimeError as exc:
        raise AgentProviderError(exc.code, uncertain=exc.uncertain) from exc

    try:
        from .writing_notes import normalize_writing_notes
        response = normalize_writing_notes(stage, payload, response)
        from .contracts import normalize_review_rejection
        response = normalize_review_rejection(stage, payload, response)
        reader = response_schema(stage, payload, response=response)
        result = reader.model_validate(response).model_dump()
        if reader is AutomaticLyricRevision:
            validate_automatic_form(payload, result)
            if isinstance(result["lyrics"], dict):
                result["lyrics"] = result["lyrics"]["sections"]
        if stage == "understanding" and state["version"] == 3:
            sources = payload["context"]["author_sources"]
            if any(not any(fact["evidence"] in text for text in sources) for fact in result["facts"]):
                raise ValueError("understanding source quote missing")
        if stage == "understanding" and state["version"] >= 4:
            if payload['context'].get('core_translation_request'):
                from .core_translation import checked_translation
                checked_translation(state, result['core_translation'], lyric_language(state))
            if payload["context"].get("scope_refresh_pending"):
                result = {**state["understanding"], **result, "ambiguities":[]}
            if "edit_sections" in result:
                allowed = {part["id"] for part in payload["context"]["lyric_sections"]}
                if (any(value not in allowed for value in result["edit_sections"])
                        or result["keep_title"] and not source["previous_draft"].get("song_title", "").strip()):
                    raise ValueError("invalid lyric scope")
                if result.get("rewrite_all") and set(result["edit_sections"]) != allowed:
                    raise ValueError("whole rewrite must allow every section")
            result["personal_response_evidence"] = select_personal_response_evidence(
                result, source, state["version"])
        if stage == "planning_generation":
            if state["version"] >= 5 and payload["input"]["target"] == "lyrics" and "music_brief" in result:
                previous = state["draft"] if source["target"] == "all" else source["previous_draft"]
                if (result["music_mode"], result["vocal_gender"]) != (previous["music_mode"], previous["vocal_gender"]):
                    raise ValueError("authored settings changed")
                # Legacy full replies follow the same author scope as compact lyric replies.
                result = {key: result[key] for key in ("song_title", "lyrics", "lyric_outline")}
            instruments = None
            if state["version"] >= 4 and "music_brief" in result:
                if state["version"] >= 5 and payload['input']['target'] != 'lyrics':
                    selected_mode = result.get('music_mode') or (
                        state.get('draft') or source.get('previous_draft') or {}).get('music_mode')
                    if state.get('backing_voice_relocation_v1') is True and selected_mode == 'lyrics':
                        result['music_brief'] = relocate_backing_voices(result['music_brief'])
                    instruments = result['music_brief']['instruments']
                # The model picks concrete instruments once. Keep persisted
                # briefs and the author API compatible with their text format.
                result["music_brief"]["instruments"] = "；".join(
                    f'{item["name"]}：{item["role"]}' for item in result["music_brief"]["instruments"])
            target = payload["input"]["target"]
            previous = state["draft"] if target == "lyrics" and source["target"] == "all" else source["previous_draft"]
            direction = source["direction"]
            if set(result) == {"music_brief"}:
                retained = previous if target == "prompt" else state["draft"]
                plan = ({key: state["plan"][key] for key in Plan.model_fields} if state.get("plan") else {
                    "music_mode": retained["music_mode"], "vocal_gender": retained["vocal_gender"],
                    "structure": result["music_brief"]["structure"], "lyric_outline": ""})
                plan["music_brief"] = result["music_brief"]
                draft = {key: retained[key] for key in (
                    "understanding", "lyrics", "music_mode", "vocal_gender")}
                draft["song_title"] = retained.get("song_title", "")
            elif set(result) == {"song_title", "lyrics", "lyric_outline"}:
                from .contracts import lyric_revision_base, lyric_revision_scope
                editable = lyric_revision_scope(payload)
                if editable is not None:
                    lyrics, structure = render_lyric_revision(result["lyrics"], lyric_revision_base(payload),
                                                              direction.get("lyric_message") or "", editable=editable)
                    if payload["context"]["understanding"]["keep_title"]:
                        result["song_title"] = previous["song_title"]
                elif any(section is None for section in result["lyrics"]):
                    raise ValueError("section reuse without understood scope")
                else:
                    lyrics, structure = render_lyrics(result["lyrics"], direction.get("lyric_message") or "",
                                                      bind_matching_text=True)
                if payload["context"].get("rewrite_all") and payload["context"]["understanding"].get("keep_title"):
                    result["song_title"] = previous["song_title"]
                plan = {"music_mode": previous["music_mode"], "vocal_gender": previous["vocal_gender"],
                        "music_brief": state.get("plan", {}).get("music_brief"),
                        "structure": structure, "lyric_outline": result["lyric_outline"]}
                draft = {"song_title": result["song_title"], "understanding": previous["understanding"], "lyrics": lyrics,
                         "music_mode": previous["music_mode"], "vocal_gender": previous["vocal_gender"]}
            else:
                lyrics, structure = render_lyrics(result["lyrics"], direction.get("lyric_message") or "",
                                                  bind_matching_text=state["version"] >= 4)
                plan = {key: result[key] for key in Plan.model_fields if key != "structure"}
                plan["structure"] = structure or plan["music_brief"]["structure"]
                draft = {"song_title": result.get("song_title", ""), "understanding": result["understanding"], "lyrics": lyrics,
                         "music_mode": plan["music_mode"], "vocal_gender": plan["vocal_gender"]}
            if target != "lyrics" and payload["context"].get("review", {}).get("repair_music_only"):
                retained = state["draft"]
                if (plan["music_mode"], plan["vocal_gender"]) != (retained["music_mode"], retained["vocal_gender"]):
                    raise ValueError("music repair changed mode or vocal")
                draft["lyrics"] = retained["lyrics"]
                draft["understanding"] = retained["understanding"]
                draft["song_title"] = retained.get("song_title", "")
                plan["lyric_outline"] = state["plan"]["lyric_outline"]
            mode = direction.get("music_mode")
            vocal = direction.get("vocal_type")
            if state["version"] >= 5:
                allowed_modes = response_json_schema(stage, payload)["properties"].get("music_mode", {}).get("enum", [])
                if allowed_modes and plan["music_mode"] not in allowed_modes:
                    raise ValueError("music mode outside requested schema")
            if target != "all" and previous:
                mode, vocal = previous["music_mode"], previous["vocal_gender"]
                if (plan["music_mode"], plan["vocal_gender"]) != (mode, vocal):
                    raise ValueError("authored settings changed")
                if state["version"] >= 5 and target == "prompt":
                    # Old six-field replies cannot invent out-of-scope writing metadata.
                    plan["lyric_outline"] = state.get("plan", {}).get("lyric_outline", "")
                if payload["context"].get("review", {}).get("repair_lyrics_only"):
                    plan["music_brief"] = state.get("plan", {}).get("music_brief")
            if mode in {"lyrics", "instrumental"} and plan["music_mode"] != mode:
                raise ValueError("music mode changed")
            if plan["music_mode"] == "lyrics" and vocal in {"male", "female"} and plan["vocal_gender"] != vocal:
                raise ValueError("vocal changed")
            # Derive the performed lyric sequence from the final in-scope text,
            # including the author's retained lyrics during prompt-only edits.
            performed = {**draft}
            if target == "prompt" and previous:
                performed["lyrics"] = previous["lyrics"]
            lyric_structure = ""
            if state["version"] >= 4 and plan["music_mode"] == "lyrics":
                lyric_structure = " → ".join(s["label"] for s in lyric_observations(performed)["sections"])
            if target == "lyrics" and previous:
                draft["music_prompt"] = previous["music_prompt"]
            else:
                draft["music_prompt"] = compile_music_prompt(plan["music_brief"], music_mode=plan["music_mode"],
                    vocal_gender=plan["vocal_gender"], language=lyric_language(state),
                    lyric_structure=lyric_structure,
                    prompt_language=_requested_music_language(source.get("user_instruction", "")) if state["version"] >= 5 else None,
                    max_length=MAX_INTERNAL_MUSIC_PROMPT_CHARS if state["version"] >= 4 else MAX_MUSIC_PROMPT_CHARS)
            # Preserve excluded author content BEFORE review so the reviewer sees
            # exactly what will be saved; never modify the draft after approval.
            result = {"plan": plan,
                      "draft": _validate_draft(draft, direction, previous, target,
                          music_prompt_limit=MAX_INTERNAL_MUSIC_PROMPT_CHARS if state["version"] >= 4 else MAX_MUSIC_PROMPT_CHARS)}
            if result["draft"]["music_mode"] == "lyrics":
                sections = lyric_observations(result["draft"])["sections"]
                result["plan"]["structure"] = " → ".join(
                    f'{s["label"]}（{len(s["characters"])}行）' for s in sections)
            result["plan"] = Plan.model_validate(result["plan"]).model_dump()
            if instruments is not None:
                result['music_instruments'] = instruments
        elif stage == "clarification" and state["version"] >= 4:
            if (not state.get("understanding", {}).get("personal_response_evidence")
                    and not result["questions"]):
                result["questions"] = [{
                    "id": "q1",
                    "title": "这首歌最想替你留下哪一层心意？",
                    "help": "可在“我自己补充”中写下一句话或真实细节，也可以按现有素材继续。",
                    "options": [
                        {"value": "own_words", "label": "补充此刻最想留下或说出的一句话"},
                        {"value": "own_scene", "label": "补充一个只属于这份心意的真实细节"},
                    ],
                }]
                if state["version"] >= 5:
                    result["questions"] = [personal_response_question(source["direction"])]
        elif stage in {"review", "review_facts", "review_craft"}:
            retain_feedback = stage == "review_craft" and state["version"] >= 5
            scoped_issues = result["issues"]
            if stage == "review_craft" and state["version"] >= 4:
                scope = review_scope(state["draft"], source["target"])
                if state["version"] >= 5:
                    result["suggestions"] = []
                    for issue in scoped_issues:
                        require_text_content(issue["reason"] if isinstance(issue, dict) else issue)
                    for area, applicable in scope.items():
                        decision = result["craft_checks"][area]
                        if applicable and decision:
                            explained = any(isinstance(issue, dict) and issue["area"] == area
                                            for issue in scoped_issues)
                            if decision["passed"] or not explained:
                                require_text_content(decision["note"])
                if state["version"] >= 5 and payload["context"].get("review_evidence_v1"):
                    from .review_evidence import bind_review_evidence
                    scoped_issues = bind_review_evidence(scoped_issues, payload["context"]["review_evidence_v1"])
                if any(isinstance(issue, dict) and not scope[issue["area"]] for issue in scoped_issues):
                    raise ValueError("review issue outside scope")
                if state["version"] >= 5:
                    for issue in scoped_issues:
                        if isinstance(issue, dict) and result["craft_checks"][issue["area"]]:
                            # A classified blocker cannot leave that area approved.
                            result["craft_checks"][issue["area"]]["passed"] = False
                if not scope["lyrics"]:
                    # Old Mandarin responses may include irrelevant annotations;
                    # keep them readable without turning them into lyric feedback.
                    result["rhyme_claims"] = []
                labels = {"lyrics": "歌词", "music_prompt": "音乐方向"}
                text_rejections = [{"issue": f'歌词：{issue["reason"]}',
                                    "include_title": "song_title" in issue["evidence_ids"]}
                    for issue in scoped_issues if isinstance(issue, dict) and issue.get("dependency") == "text"
                    and issue["area"] == "lyrics" and issue.get("evidence_ids")]
                if text_rejections:
                    result["text_rejections_v1"] = text_rejections
                result["issues"] = [f'{labels[issue["area"]]}：{issue["reason"]}' if isinstance(issue, dict) else issue
                                    for issue in scoped_issues]
            if stage == "review_facts":
                result = resolve_fact_references(result, payload["context"]["source_units"])
            audit_issues = []
            lyric_issues = list(payload["context"].get("lyric_issues",
                                                     payload["context"].get("layout_issues", [])))
            if stage != "review_craft":
                audit_issues.extend(check_factual_review(result, payload["context"]["audit_lines"], payload["context"]["author_sources"]))
            if stage != "review_facts":
                audit_issues.extend(payload["context"].get("music_issues", []))
                audit_issues.extend(check_craft_review({**result, "issues": scoped_issues}, state["draft"], source["target"]))
                if stage == "review_craft" and state["version"] == 4 and source["target"] != "prompt":
                    direction = source["direction"]
                    lyric_issues.extend(lyric_language_issues(
                        state["draft"], lyric_language(state), direction.get("lyric_message", ""),
                        direction.get("recipient_name", "")))
                    lyric_issues.extend(lyric_message_repetition_issues(
                        state["draft"], direction.get("lyric_message", ""), lyric_language(state),
                        source.get("user_instruction", "")))
            if stage != "review_facts" and source["target"] != "prompt" and state["draft"]["music_mode"] == "lyrics":
                if state["version"] >= 4:
                    # Rhyme groups are reviewer annotations. Bad line references
                    # must not force a rewrite when the independent craft verdict
                    # accepts the actual lyric; discard only the invalid claims.
                    result["rhyme_claims"] = [
                        claim for claim in result["rhyme_claims"]
                        if not check_rhyme_claims([claim], payload["context"]["lyric_observations"])
                    ]
                else:
                    audit_issues.extend(check_rhyme_claims(result["rhyme_claims"], payload["context"]["lyric_observations"]))
            audit_issues = [*lyric_issues, *audit_issues]
            if audit_issues:
                result["passed"] = False
                combined = [*audit_issues, *result["issues"]]
                # The wire limit applies to model issues, not combined repair feedback.
                result["issues"] = list(dict.fromkeys(combined)) if retain_feedback else combined[:10]
            requires_author_edit = stage != "review_craft" and preserved_content_blocked(result,
                payload["context"]["audit_lines"], payload["context"]["author_sources"], source["target"])
            if stage == 'review_craft' and state['version'] >= 5:
                from .review_evidence import locked_lyric_text_blocked
                if locked_lyric_text_blocked(scoped_issues, state['draft'],
                        payload['context'].get('lyric_edit_scope'), payload['context'].get('review_evidence_v1', [])):
                    result['requires_scope_edit'] = True
            # A model verdict cannot waive the author's exact wording requirement.
            message = source["direction"].get("lyric_message", "")
            draft = state.get("draft", {})
            core_issues = lyric_message_presence_issues(draft, message)
            if core_issues:
                lyric_issues.extend(core_issues)
                combined = [*core_issues, *result["issues"]]
                result.update(passed=False, issues=(list(dict.fromkeys(combined)) if retain_feedback else
                                                    [*core_issues, *result["issues"][:9]]))
            if requires_author_edit:
                result["requires_author_edit"] = True
            if stage == "review_craft" and state["version"] >= 5 and source["target"] == "all" and draft["music_mode"] == "lyrics":
                checks = result["craft_checks"]
                music_issues = payload["context"].get("music_issues", [])
                # Classified or deterministic music failures can freeze approved
                # lyrics even if the music flag contradicts a specific issue.
                # Unclassified old responses keep general rework.
                result["repair_music_only"] = bool(
                    not result["passed"] and not lyric_issues and (scoped_issues or music_issues)
                    and all(isinstance(issue, dict) and issue["area"] == "music_prompt" for issue in scoped_issues)
                    and checks["lyrics"] and checks["lyrics"]["passed"]
                    and checks["music_prompt"])
                if (not result["passed"] and not music_issues and (scoped_issues or lyric_issues)
                        and all(isinstance(issue, dict) and issue["area"] == "lyrics" for issue in scoped_issues)
                        and checks["lyrics"] and checks["music_prompt"] and checks["music_prompt"]["passed"]):
                    result["repair_lyrics_only"] = True
        require_json_text(result)
        return result
    except (AttributeError, KeyError, TypeError, ValueError, IndexError) as exc:
        # The provider response is already received; this is a content failure.
        raise AgentProviderError("invalid_model_output") from exc
