"""Microsoft Agent Framework stages; imported only by the isolated process.

No Django, database connection, tools or telemetry exporters. HTTP rejections
use the shared bounded retry policy; accepted responses are never replayed.
"""

import asyncio
import json
import logging
import time

import httpx2

from agent_framework import Agent
from agent_framework.openai import OpenAIChatCompletionClient
from openai import AsyncOpenAI, APIConnectionError, APIStatusError, APITimeoutError
from pydantic import ValidationError

from .contracts import STAGE_SCHEMAS, MusicRepair, LyricRevision, AutomaticLyricRevision, validate_automatic_form, response_schema, response_json_schema, lyric_revision_base, lyric_revision_scope, LyricRevisionUnderstanding, LyricScopeAfterAnswers, EvidenceQualityReview, TextDependencyQualityReview
from .inputs import render_user_input
from .preview import project_preview
from .streaming import JsonRootEnd, StreamEnd, TrackedStream
from .prompts import instructions, INTERVIEW_OUTPUT_LANGUAGE
from .prosody import review_scope
from .providers.siliconflow import API_BASE_URL, HTTP_TIMEOUT_SECONDS, MODEL_ID, MATERIAL_MODEL_ID, ProviderResponseError, validate_review_model
from .interview.contracts import InterviewBoundaryRepair, InterviewSummary
from .music_prompt import MAX_MUSIC_PROMPT_CHARS, _requested_music_language
from story_to_song.engine.model_retry import AsyncRetryTransport

STAGE_OUTPUT_TOKENS = {
    "interview_material": 256,
    "interview_question": 3072,
    "interview_guided": 4096,
    "interview_guided_summary": 4096,
    "interview_review": 6144,
    "interview_summary": 4096,
    "interview_summary_check": 2048,
    "understanding": 4096,
    "clarification": 4096,
    "planning_generation": 16384,
    "review_craft": 8192,
    # Legacy reviews may include a per-line matrix for up to 120 lines.
    "review": 16384,
    "review_facts": 16384,
}

INTERVIEW_THINKING_BUDGETS = {"interview_guided": 256, "interview_guided_summary": 256, "interview_question": 256, "interview_review": 256, "interview_summary": 256,
                            "interview_material": 256, "interview_summary_check": 256}


def _bounded_lyric_scope(stage: str, payload: dict, output_type: type) -> bool:
    return stage == "understanding" and payload.get("version") == 5 and issubclass(output_type, (LyricRevisionUnderstanding, LyricScopeAfterAnswers))


def _bounded_unchanged_lyric_repair(stage: str, payload: dict, output_type: type) -> bool:
    context = payload.get("context", {})
    return (stage == "planning_generation" and payload.get("version") == 5
            and issubclass(output_type, LyricRevision) and payload.get("input", {}).get("target") == "lyrics"
            and context.get("compact_lyric_repair_v1") is True
            and context.get("unchanged_lyric_recovery_v1") is True)


def _default_model(stage: str, payload: dict, output_type: type) -> str:
    if (stage == "planning_generation" and payload.get("version") == 5
            and payload.get("input", {}).get("target") == "all"
            and payload.get("input", {}).get("direction", {}).get("lyric_message")
            and payload.get("context", {}).get("unchanged_core_recovery_v1") is True
            and not issubclass(output_type, (MusicRepair, LyricRevision))):
        return MATERIAL_MODEL_ID
    if _bounded_unchanged_lyric_repair(stage, payload, output_type):
        return MATERIAL_MODEL_ID
    if _bounded_lyric_scope(stage, payload, output_type):
        return MATERIAL_MODEL_ID
    if stage == "planning_generation" and payload.get("context", {}).get("planning_format_repair"):
        return MATERIAL_MODEL_ID
    if stage in {"interview_review", "interview_material", "interview_summary", "interview_summary_check", "interview_guided_summary"} or (stage in {"interview_question", "interview_guided"} and payload.get("input", {}).get("answers")):
        return MATERIAL_MODEL_ID
    budget = payload.get("context", {}).get("music_repair_budget")
    chars = budget.get("current_final_prompt_chars") if isinstance(budget, dict) else None
    if (stage == "planning_generation" and payload.get("version", 2) >= 5
            and issubclass(output_type, MusicRepair)
            and (type(chars) is int and chars > MAX_MUSIC_PROMPT_CHARS
                 or isinstance(budget, dict) and (budget.get("instrument_names_only") is True
                                            or budget.get("instrument_roles_only") is True
                                            or budget.get("timeline_only") is True
                                            or budget.get("format_only") is True)
                 and payload.get("context", {}).get("review", {}).get("repair_music_only") is True)
            and _requested_music_language(payload.get("input", {}).get("user_instruction", "")) != "en"):
        # Compact or clarify an existing brief; lyric writing and normal edits keep their model.
        return MATERIAL_MODEL_ID
    return MODEL_ID


async def _run(stage: str, payload: dict, api_key: str, timeout: int, *, model_id: str | None = None, on_preview=None) -> dict:
    if stage not in STAGE_SCHEMAS or not isinstance(payload, dict):
        raise ProviderResponseError("invalid_provider_request")
    if model_id is not None:
        try:
            validate_review_model(model_id)
            if stage != "review_craft" or payload.get("version", 2) < 5:
                raise ValueError("review_model_outside_scope")
        except (ValueError, TypeError) as exc:
            raise ProviderResponseError("invalid_provider_request") from exc
    if stage == "planning_generation" and payload.get("context", {}).get("planning_format_repair"):
        from .format_repair import checked
        received = checked(payload)["source"]
        if set(received) == set(response_schema(stage, payload).model_fields):
            return _validated_result(stage, payload, received, response_schema(stage, payload),
                                     json.dumps(received, ensure_ascii=False))
    streaming = on_preview is not None and stage in {"understanding", "planning_generation", "review_craft"} and payload.get("version", 2) >= 5
    end = StreamEnd()
    responses = []

    async def track_response(response):
        if response.status_code == 200:
            responses.append(response)
            if response.is_stream_consumed:
                end.feed(response.content)
            else:
                response.stream = TrackedStream(response.stream, end)

    http_options = {"http_client": httpx2.AsyncClient(transport=AsyncRetryTransport(timeout),
        event_hooks={"response": [track_response]} if streaming else {})}
    # Disable broad SDK retries; the shared transport only retries definite rejections.
    async with AsyncOpenAI(api_key=api_key, base_url=API_BASE_URL, timeout=timeout, max_retries=0, **http_options) as sdk:
        output_type = response_schema(stage, payload)
        default_model = _default_model(stage, payload, output_type)
        client = OpenAIChatCompletionClient(
            model=model_id if model_id is not None else default_model,
            async_client=sdk, instruction_role="system",
            function_invocation_configuration={"enabled": False, "max_iterations": 1},
        )
        revision_base = lyric_revision_base(payload) if issubclass(output_type, LyricRevision) else None
        editable = lyric_revision_scope(payload) if issubclass(output_type, LyricRevision) else None
        schema = response_json_schema(stage, payload)
        target = payload.get("input", {}).get("target")
        draft = payload.get("context", {}).get("draft", {})
        scope = (review_scope(draft, target) if stage == "review_craft" and payload.get("version", 2) >= 5
                 and target in {"all", "lyrics", "prompt"} and draft.get("music_mode") in {"lyrics", "instrumental"} else None)
        stage_instructions = instructions(stage, payload.get("version", 2),
            core_translation_policy=payload.get('context', {}).get('core_translation_v1') is True,
            repair_music_only=issubclass(output_type, MusicRepair),
            repair_lyrics_only=issubclass(output_type, LyricRevision),
            automatic_lyric_repair=payload.get("context", {}).get("compact_lyric_repair_v1") is True,
            explicit_lyric_replan=output_type is AutomaticLyricRevision,
            revision_scope_only=output_type is LyricScopeAfterAnswers,
            review_lyrics=scope["lyrics"] if scope else True,
            review_music=scope["music_prompt"] if scope else True,
            mandarin_rhyme_applicable=payload.get("context", {}).get("mandarin_rhyme_applicable", True),
            lyric_language=payload.get("context", {}).get("lyric_language") or
                payload.get("input", {}).get("direction", {}).get("lyric_language") or "zh",
            interface_language=payload.get('input', {}).get('direction', {}).get('interface_language', 'zh'))
        if stage == "review_craft" and payload.get("version") == 5 and payload.get("context", {}).get("review_output_repair") is True:
            from .review_recovery import INSTRUCTIONS
            stage_instructions = INSTRUCTIONS + "\n\n" + stage_instructions
        if output_type is InterviewBoundaryRepair:
            from .prompts import ROOT, interview_music_scope, interview_boundary_scope
            stage_instructions = (ROOT / "interview_boundary_repair.md").read_text(encoding="utf-8").replace("{music_scope}", interview_music_scope()).replace("{boundary_scope}", interview_boundary_scope())
        # Creative guidance belongs in messages; native descriptions are not an instruction guarantee.
        if ((stage != "planning_generation" or payload.get("version", 2) < 5
                or issubclass(output_type, MusicRepair))
                and not (stage == "review_craft" and payload.get("version") == 5 and scope is not None)):
            # Questions and fallback/legacy stages still need message guidance.
            # Scoped v5 reviews retain the identical native response_format contract.
            stage_instructions += ("\n输出必须符合以下 JSON Schema；这只是输出契约，不是创作素材。只返回实例对象，不返回 Schema 本身：\n"
                                   + json.dumps(schema, ensure_ascii=False, separators=(",", ":")))
        if stage == "review_craft" and payload.get("context", {}).get("review_evidence_v1"):
            from .prompts import ROOT
            stage_instructions += "\n" + (ROOT / "review_evidence.md").read_text(encoding="utf-8")
        from .interview.text_repair import InterviewSummaryTextRepair
        if output_type is InterviewSummaryTextRepair:
            from .prompts import ROOT
            stage_instructions = (ROOT / 'interview_summary_text_repair.md').read_text(encoding='utf-8') + '\n' + json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
        if stage.startswith("interview_"):
            language = payload.get("input", {}).get("direction", {}).get("interface_language", "zh")
            stage_instructions += "\n" + INTERVIEW_OUTPUT_LANGUAGE.get(language, INTERVIEW_OUTPUT_LANGUAGE["zh"])
        if scope:
            names = "、".join(label for key, label in (("lyrics", "歌词"), ("music_prompt", "实际音乐提示")) if scope[key])
            header = f"本轮必须分别审核：{names}。music_mode只表示有无演唱，不能作为本轮修改或审核范围；不要跳过上述对象，不适用项才为null。"
            if not scope["lyrics"]:
                header += "本轮rhyme_claims必须为空数组，不生成歌词韵脚声明或歌词润色建议。"
            if scope["music_prompt"]:
                header += "context.draft.music_mode和vocal_gender是本曲已确定的真实音乐生成参数，music_prompt须与其一致；自动选项不是在审核时重新选择声别的许可。"
                header += "有明确值的生成参数与音乐提示冲突是阻断问题，必须列入music_prompt的issues并给出失败结论，不能因只有一处或整体可执行而降为suggestions。"
            stage_instructions = header + "\n\n" + stage_instructions
        formatting = stage == "planning_generation" and bool(payload.get("context", {}).get("planning_format_repair"))
        if formatting:
            from .format_repair import checked
            from .prompts import ROOT
            checked(payload)
            stage_instructions = ((ROOT / "planning_format_repair.md").read_text(encoding="utf-8")
                                  + "\n" + json.dumps(schema, ensure_ascii=False, separators=(",", ":")))
        agent = Agent(client=client, name=f"story_to_song_{stage}", instructions=stage_instructions, tools=[])
        # SiliconFlow uses max_tokens; MAF's generic max_tokens option maps to
        # OpenAI's max_completion_tokens, so supply the provider field explicitly.
        max_tokens = STAGE_OUTPUT_TOKENS[stage]
        if stage == "review_facts" and payload.get("version", 2) >= 4:
            max_tokens = 4096
        # Keep a bounded fidelity check as well as reasoning about follow-up questions.
        interview_budget = INTERVIEW_THINKING_BUDGETS.get(stage, 0)
        if stage in {"interview_question", "interview_guided"} and not payload.get("input", {}).get("answers"):
            interview_budget = 0
        thinking = bool(interview_budget) or stage in {"planning_generation", "review", "review_facts", "review_craft"}
        thinking_budget = interview_budget or (512 if stage == "review_craft" and payload.get("version", 2) >= 5
                                               and model_id in (None, MODEL_ID) else 1024)
        if (stage == "planning_generation" and payload.get("version") == 5
                and issubclass(output_type, LyricRevision)
                and payload.get("context", {}).get("compact_lyric_repair_v1") is True):
            thinking_budget = 512
        if formatting:
            thinking_budget = 256
        if (stage == "planning_generation" and payload.get("version", 2) >= 5
                and not formatting and issubclass(output_type, MusicRepair)
                and default_model == MATERIAL_MODEL_ID
                and payload.get("context", {}).get("review", {}).get("repair_music_only") is True):
            thinking_budget = 256
        bounded_music_repair = (stage == "planning_generation" and payload.get("version") == 5
                       and issubclass(output_type, MusicRepair) and default_model == MATERIAL_MODEL_ID
                       and payload.get("context", {}).get("review", {}).get("repair_music_only") is True
                       and (payload.get("context", {}).get("music_repair_budget", {}).get("instrument_names_only") is True
                            or payload.get("context", {}).get("music_repair_budget", {}).get("instrument_roles_only") is True
                            or payload.get("context", {}).get("music_repair_budget", {}).get("timeline_only") is True
                            or payload.get("context", {}).get("music_repair_budget", {}).get("format_only") is True))
        bounded_scope = _bounded_lyric_scope(stage, payload, output_type)
        bounded_lyric_repair = _bounded_unchanged_lyric_repair(stage, payload, output_type)
        if bounded_scope or bounded_lyric_repair:
            thinking = True
            thinking_budget = 256
        options = {
            "temperature": 0.1 if stage in {"interview_summary", "interview_guided_summary", "interview_summary_check"} else 0.35,
            # Native lyric arrays no longer depend on newline escaping. Bound
            # the creative wire to its in-scope fields; validate every result.
            "response_format": {"type": "json_schema", "json_schema": {
                "name": f"story_to_song_{stage}", "strict": True, "schema": schema,
            }} if stage == "planning_generation" or payload.get("version", 2) >= 5 or (payload.get("version", 2) >= 3 and stage != "clarification") else {"type": "json_object"},
            "extra_body": {
                "max_tokens": max_tokens,
                "enable_thinking": thinking,
                **({"thinking_budget": thinking_budget, "reasoning_effort": "low" if stage.startswith("interview_") or formatting or bounded_scope or bounded_music_repair or bounded_lyric_repair else "high"}
                   if thinking else {}),
            },
        }
        if streaming:
            updates = agent.run(render_user_input(payload, stage), stream=True, options=options)
            text, last, shown = "", 0.0, {}
            root_end = JsonRootEnd() if stage == "planning_generation" else None
            async for update in updates:
                # update.text excludes reasoning content and tool payloads.
                text += update.text
                if len(text) > 128_000:
                    raise ProviderResponseError("invalid_provider_response", uncertain=True)
                closed = root_end.feed(update.text) if root_end else None
                if root_end and root_end.stalled:
                    for response in responses:
                        await response.aclose()
                    raise ProviderResponseError("model_output_stalled", private_output=text)
                if closed is not None:
                    prefix = text[:closed]
                    try:
                        try:
                            parsed = json.loads(prefix.lstrip(), object_pairs_hook=_unique_object)
                        except json.JSONDecodeError as exc:
                            raise ProviderResponseError("invalid_model_json", private_output=prefix) from exc
                        _validated_result(stage, payload, parsed, output_type, prefix)
                    except ProviderResponseError:
                        # A closed invalid first object cannot become valid by appending text.
                        # Close the accepted response; do not retry or accept a partial result.
                        for response in responses:
                            await response.aclose()
                        raise
                if update.text and time.monotonic() - last >= 0.7:
                    preview = project_preview(text, stage, payload.get("input", {}).get("direction", {}).get("lyric_message") or "", revision_base=revision_base, editable=editable, interface_language=payload.get("input", {}).get("direction", {}).get("interface_language", "zh"), review_areas=scope)
                    if preview and preview != shown:
                        on_preview(preview)
                        shown = preview
                    last = time.monotonic()
            response = await updates.get_final_response()
            if not end.done or end.invalid or response.finish_reason not in {"stop", "length"}:
                raise ProviderResponseError("invalid_provider_response", uncertain=True)
            preview = project_preview(response.text, stage, payload.get("input", {}).get("direction", {}).get("lyric_message") or "", revision_base=revision_base, editable=editable, interface_language=payload.get("input", {}).get("direction", {}).get("interface_language", "zh"), review_areas=scope)
            if preview and preview != shown:
                on_preview(preview)
        else:
            response = await agent.run(render_user_input(payload, stage), options=options)
        try:
            parsed = json.loads(response.text, object_pairs_hook=_unique_object)
        except json.JSONDecodeError as exc:
            if response.finish_reason != "length":
                raise ProviderResponseError("invalid_model_json", private_output=response.text) from exc
            # Some provider responses finish at the token cap after emitting a
            # complete JSON result followed by irrelevant extra text. Recover
            # only a complete leading object; the schema validation below is
            # still mandatory. A cut-off JSON object remains a truncation.
            text = response.text.lstrip()
            try:
                parsed, _ = json.JSONDecoder(object_pairs_hook=_unique_object).raw_decode(text)
            except json.JSONDecodeError as truncated:
                # A whitespace loop can leave complete fields without the root
                # closing brace. Never complete strings, arrays or field values.
                try:
                    if stage != "planning_generation" or payload.get("version", 2) < 5:
                        raise ValueError("root recovery outside scope")
                    parsed = _close_root_object(text)
                    reader = output_type if issubclass(output_type, (LyricRevisionUnderstanding,LyricScopeAfterAnswers,EvidenceQualityReview,TextDependencyQualityReview)) else response_schema(stage, payload, response=parsed)
                    if set(parsed) != set(reader.model_fields):
                        raise ValueError("incomplete root fields")
                except (ValueError, TypeError):
                    raise ProviderResponseError("model_output_truncated",
                                                private_output=response.text) from truncated
            if not isinstance(parsed, dict):
                raise ProviderResponseError("model_output_truncated",
                                            private_output=response.text)
        return _validated_result(stage, payload, parsed, output_type, response.text)


def _validated_result(stage, payload, parsed, output_type, raw_output):
    try:
        if stage == "review_craft":
            from .review_recovery import is_empty_review
            if is_empty_review(payload, parsed):
                raise ProviderResponseError("invalid_model_schema", fields=["craft_checks"], private_output=raw_output)
        if stage == "interview_guided":
            from .interview.guided import resolve_evidence_references
            try:
                parsed = resolve_evidence_references(parsed, payload.get("input", {}).get("answers", []))
            except ValueError as error:
                raise ProviderResponseError("invalid_model_schema", fields=["coverage"], private_output=raw_output) from error
        elif stage == "interview_summary_check" and payload.get("context", {}).get("guided_flow"):
            from .interview.summary_check import resolve_summary_references
            try:
                parsed = resolve_summary_references(parsed, payload.get("input", {}).get("answers", []))
            except ValueError as error:
                raise ProviderResponseError("invalid_model_schema", fields=["source_quotes"], private_output=raw_output) from error
        if issubclass(output_type, (LyricRevisionUnderstanding, LyricScopeAfterAnswers)):
            actions = parsed.get("edit_sections")
            ids = [part["id"] for part in payload["context"]["lyric_sections"]]
            if (not isinstance(actions, dict) or set(actions) != set(ids)
                    or any(not isinstance(item, dict) or set(item) != {"change", "action"}
                           or not isinstance(item["change"], str) or len(item["change"]) > 200
                           or item["action"] not in ("keep", "edit")
                           or bool(item["change"].strip()) != (item["action"] == "edit")
                           for item in actions.values())):
                raise ProviderResponseError("invalid_model_schema", fields=["edit_sections"], private_output=raw_output)
            # Keep checkpoints and the application contract as ordered section IDs.
            parsed = {**parsed, "edit_sections": [key for key in ids if actions[key]["action"] == "edit"]}
        from .writing_notes import normalize_writing_notes
        parsed = normalize_writing_notes(stage, payload, parsed)
        from .contracts import normalize_review_rejection
        parsed = normalize_review_rejection(stage, payload, parsed)
        reader = output_type if issubclass(output_type, (LyricRevisionUnderstanding,LyricScopeAfterAnswers,EvidenceQualityReview,TextDependencyQualityReview)) else response_schema(stage, payload, response=parsed)
        if (stage in {"interview_summary", "interview_guided_summary"} and payload.get("version", 2) >= 5 and reader is InterviewSummary
                and (parsed.get("composition") != "complete" or "boundaries" not in parsed)):
            raise ProviderResponseError("invalid_model_schema", fields=["composition", "boundaries"], private_output=raw_output)
        if stage == "interview_question":
            focus = payload.get("context", {}).get("review", {}).get("next_focus")
            expected_kind = {"moments": "experience", "details": "experience",
                             "emotion": "preference", "music_expectations": "preference"}.get(focus)
            if parsed.get("option_kind") not in {"experience", "preference"} or (
                    expected_kind and parsed["option_kind"] != expected_kind):
                raise ProviderResponseError("invalid_model_schema", fields=["option_kind"], private_output=raw_output)
        if stage == "interview_material" and payload.get("version", 2) >= 5 and type(parsed.get("emotion_confirmed")) is not bool:
            raise ProviderResponseError("invalid_model_schema", fields=["emotion_confirmed"], private_output=raw_output)
        if (stage == "interview_review" and payload.get("version", 2) >= 5
                and isinstance(parsed.get("emotion"), list) and any(isinstance(item, dict)
                    and item.get("basis") not in {"stated", "inferred"} for item in parsed["emotion"])):
            raise ProviderResponseError("invalid_model_schema", fields=["emotion/basis"], private_output=raw_output)
        if issubclass(reader, (LyricRevisionUnderstanding,LyricScopeAfterAnswers)) and "rewrite_all" not in parsed:
            raise ProviderResponseError("invalid_model_schema", fields=["rewrite_all"], private_output=raw_output)
        result = reader.model_validate(parsed).model_dump()
        if reader is AutomaticLyricRevision:
            try:
                validate_automatic_form(payload, result)
            except ValueError as error:
                raise ProviderResponseError("invalid_model_schema", fields=["lyrics"], private_output=raw_output) from error
        if stage == "planning_generation" and payload.get("context", {}).get("planning_format_repair"):
            from .format_repair import check_result
            try:
                check_result(payload, result)
            except ValueError as exc:
                raise ProviderResponseError("format_repair_changed_content", private_output=raw_output) from exc
        return result
    except ValidationError as exc:
        # Only known field names and error types, never values/messages.
        allowed = {"plan", "draft", "summary", "facts", "feelings", "statement", "ambiguities", "questions", "id", "title", "help", "options", "value", "label", "intent", "structure", "details", "boundaries", "music_mode", "vocal_gender", "music_brief", "lyric_outline", "song_title", "genre", "emotion", "rhythm", "vocal", "instruments", "production", "restrictions", "understanding", "lyrics", "music_prompt", "passed", "issues", "fact_checks", "kind", "supported", "evidence", "evidence_refs", "reason", "reference", "source", "lines", "str", "AuthorLine", "rhyme_claims", "family", "craft_checks", "suggestions", "name", "role", "note", "one_thing", "reference_song", "creator", "method"}
        allowed.update({"text", "edit_sections", "keep_title", "rewrite_all"})
        allowed.update({"area", "evidence_ids"})
        allowed.update({"composition", "quote", "answer_id"})
        fields = ["/".join(str(part) if isinstance(part, int) or part in allowed else "<extra>" for part in error["loc"]) for error in exc.errors(include_input=False, include_url=False, include_context=False)]
        raise ProviderResponseError("invalid_model_schema", fields=fields[:8], private_output=raw_output) from exc


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            # Never let the last field silently replace an earlier decision.
            raise json.JSONDecodeError("duplicate field", "", 0)
        result[key] = value
    return result


def _close_root_object(text: str) -> dict:
    stripped = text.rstrip(" \t\r\n")
    if not text.startswith("{") or stripped == text:
        raise ValueError("not a whitespace tail")
    # Numeric prefixes may be genuinely truncated; current planning root fields
    # end with a complete string, collection or null, never a number.
    if not stripped.endswith(('"', '}', ']', 'null')):
        raise ValueError("incomplete final value")

    return json.loads(stripped + "}", object_pairs_hook=_unique_object)


def run_stage(stage: str, payload: dict, api_key: str, timeout: int = HTTP_TIMEOUT_SECONDS, *, model_id: str | None = None, on_preview=None) -> dict:
    # Dependency logs and tracebacks may contain private messages or HTTP bodies.
    previous_log_level = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    async def execute():
        # Backoff and successful streaming share the original stage deadline.
        async with asyncio.timeout(timeout):
            return await _run(stage, payload, api_key, timeout, model_id=model_id,
                              **({"on_preview": on_preview} if on_preview is not None else {}))
    try:
        return asyncio.run(execute())
    except ProviderResponseError:
        raise
    except (APITimeoutError, TimeoutError) as exc:
        raise ProviderResponseError("provider_timeout", uncertain=True) from exc
    except APIStatusError as exc:
        raise ProviderResponseError("provider_unavailable" if exc.status_code >= 500 else "provider_rejected", uncertain=exc.status_code >= 500) from exc
    except APIConnectionError as exc:
        raise ProviderResponseError("provider_unavailable", uncertain=True) from exc
    except Exception as exc:
        # MAF wraps SDK errors; inspect types only, never their private messages.
        cause = exc
        for _ in range(5):
            if isinstance(cause, APITimeoutError):
                raise ProviderResponseError("provider_timeout", uncertain=True) from exc
            if isinstance(cause, APIStatusError):
                raise ProviderResponseError("provider_unavailable" if cause.status_code >= 500 else "provider_rejected", uncertain=cause.status_code >= 500) from exc
            if isinstance(cause, APIConnectionError):
                raise ProviderResponseError("provider_unavailable", uncertain=True) from exc
            cause = getattr(cause, "inner_exception", None) or cause.__cause__
            if cause is None:
                break
        raise ProviderResponseError("invalid_model_output", uncertain=True) from exc
    finally:
        # Isolated production calls stay private; embedded callers retain their logging.
        logging.disable(previous_log_level)
