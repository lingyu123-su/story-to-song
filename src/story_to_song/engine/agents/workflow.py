"""Durable, bounded routing between framework Agents and author clarification.

The model returns content only. All routes and budgets are application decisions.
"""

import hashlib
import json

from .contracts import MAX_PLAN_ROUNDS, MAX_STAGE_CALLS, MAX_STAGE_CALLS_V4, MAX_STAGE_CALLS_V5
from .service import AgentProviderError
from .music_prompt import MAX_MUSIC_PROMPT_CHARS, music_brief_issues, music_rule_issues
from .context import lyric_language, stage_payload, _review_payload_hash
from .progress import record_check
from .review_evidence import text_rejection_hash
from .fidelity import lyric_rule_issues, lyric_message_presence_issues, personal_response_sources, lyric_language_body, lyric_message_observation
from .lyrics import rewrite_issues, revision_noop_issues
from story_to_song.engine.generations.providers.mureka import (
    contains_lyrics, contains_lyric_instructions, arrangement_entry_issues, lyric_structure_issues, vocal_direction_issues,
)


_UNCHANGED_REVIEW_COPY = {
    'zh': '本轮待审核内容没有变化。请按保留的具体反馈修改作品。',
    'en': 'The content to review is unchanged. Revise the work using the specific feedback retained below.',
    'fr': 'Le contenu à vérifier est inchangé. Modifiez l’œuvre en suivant les remarques précises conservées ci-dessous.',
    'ru': 'Материал для проверки не изменился. Доработайте произведение по конкретным замечаниям, сохранённым ниже.',
    'ja': '確認対象の内容が変わっていません。以下に残した具体的な指摘に沿って作品を修正してください。',
    'ko': '검토할 내용이 바뀌지 않았습니다. 아래에 남긴 구체적인 피드백에 따라 작품을 수정해 주세요.',
}


def _lyric_feedback_key(state):
    draft = state.get("draft", {})
    value = [state.get("version"), state.get("input"), state.get("author_sources"), draft.get("song_title"), draft.get("lyrics")]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def stage_after_answers(state: dict) -> str:
    from .contracts import lyric_revision_base
    if (state.get("version",2) >= 5 and state.get("input",{}).get("target") == "lyrics"
            and "edit_sections" in (state.get("understanding") or {})
            and lyric_revision_base({"input":state["input"]})):
        state["scope_refresh_pending"] = True
        state.pop("scope_after_answers",None)
        return "understanding"
    return "planning_generation"


def advance(stage: str, state: dict, result: dict) -> tuple[str, bool]:
    """Update the private checkpoint; return (next stage, waiting for author)."""
    if stage == "review_craft" and state.get("version") == 5:
        state.pop("review_output_repair", None)
    lyric_order_issues = []
    lyric_repair = (state["version"] >= 5 and state["input"]["target"] == "all"
                    and state.get("review", {}).get("repair_lyrics_only") is True)
    if (state["version"] >= 5 and (state["input"]["target"] == "lyrics" or lyric_repair)
            and stage in {"planning_generation", "review_craft"}):
        draft = result["draft"] if stage == "planning_generation" else state["draft"]
        if lyric_structure_issues(draft["music_prompt"], draft.get("lyrics"), check_timeline=False):
            lyric_order_issues.append(
                "自动歌词返工已改变唱段，和保留的音乐演唱顺序不一致；下一轮整体联动重写歌词与音乐，统一实际曲式。"
                if lyric_repair else
                "本轮只修改歌词，音乐提示保持原样；当前唱段与保留的演唱顺序不一致。"
                "请按music_prompt的演唱顺序修正歌词段落和编号；需要改变曲式时由作者选择整体修改。")
    if stage == "understanding":
        if state.get('core_translation_v1') is True and 'core_translation' in result:
            from .core_translation import checked_translation, bind_translation
            binding = checked_translation(state, result['core_translation'], lyric_language(state))
            bind_translation(state, binding)
            result = {key: value for key, value in result.items() if key != 'core_translation'}
        state["understanding"] = result
        if state.pop("scope_refresh_pending",False):
            state["scope_after_answers"] = True
            return "planning_generation",False
        if state.get("direct_to_planning") is True:
            return "planning_generation", False
        evidence = result.get("personal_response_evidence")
        if (state["version"] >= 5 and result.get("ambiguities") == []
                and isinstance(evidence, str) and evidence.strip()
                and evidence.strip().rstrip("。.!！?？；;").strip()
                not in state['input'].get('original_lyric_message', state["input"]["direction"].get("lyric_message", ""))
                and any(evidence in text for text in personal_response_sources(state["input"]))):
            # Confirmed author material and no unresolved question: automatic
            # music choices are writing decisions, not another paid model call.
            state["questions"] = []
            return "planning_generation", False
        return "clarification", False
    if stage == "clarification":
        state["questions"] = result["questions"]
        return ("clarification", True) if result["questions"] else ("planning_generation", False)
    if stage == "planning_generation":
        state.pop("unchanged_lyric_repair_hash_v1", None)
        state.pop("unchanged_core_repair_hash_v1", None)
        state.pop("planning_format_repair", None)
        previous_review = state.get("review") or {}
        previous_hash = previous_review.get("review_payload_hash_v1")
        previous_lyrics = state.get("draft", {}).get("lyrics")
        previous_bound = bool(state["version"] == 5 and state.get("unchanged_lyric_recovery_v1") is True
                              and state["input"]["target"] == "all"
                              and state["input"]["direction"].get("lyric_message")
                              and isinstance(previous_hash, str) and state.get("draft")
                              and previous_hash == _review_payload_hash(state))
        state["plan"] = result["plan"]
        state["draft"] = result["draft"]
        if state['version'] >= 5:
            if not lyric_repair or result.get('music_instruments') is not None:
                state['music_instruments'] = result.get('music_instruments')
        pending = state.get("lyric_feedback_pending")
        if pending and pending["key"] != _lyric_feedback_key(state):
            state.pop("lyric_feedback_pending", None)
            pending = None
        state["planning_round"] += 1
        pending_text = [item for item in previous_review.get("text_rejections_v1", [])
                        if state["version"] >= 5
                        if item.get("hash") == text_rejection_hash(state, include_title=item["include_title"])]
        state.pop("fact_review", None)
        issues = []
        lyric_issues = []
        music_issues = []
        if state["version"] >= 5 and state["input"]["target"] != "prompt":
            lyric_issues = lyric_rule_issues(
                state["draft"], state["input"]["direction"], state["input"]["target"],
                lyric_language(state), state["input"].get("user_instruction", ""))
            lyric_issues.extend(lyric_order_issues)
            lyric_issues.extend(rewrite_issues(state))
            lyric_issues.extend(revision_noop_issues(state))
            issues.extend(lyric_issues)
        if state["version"] >= 5 and state["input"]["target"] != "lyrics":
            music_issues = music_rule_issues(state["draft"], state["plan"].get("music_brief", {}),
                          user_instruction=state["input"].get("user_instruction", ""), language=lyric_language(state),
                          instruments=state.get('music_instruments'))
            issues.extend(music_issues)
        elif state["version"] == 4 and state["input"]["target"] != "lyrics":
            issues.extend(music_brief_issues(state["plan"].get("music_brief", {}), enforce_budget=False,
                                            check_fragment_ends=False))
            issues.extend(arrangement_entry_issues(state["draft"].get("music_prompt", "")))
            issues.extend(vocal_direction_issues(state["draft"]["music_prompt"],
                state["draft"]["music_mode"], state["draft"]["vocal_gender"]))
            if contains_lyric_instructions(state["draft"].get("music_prompt", "")):
                issues.append("音乐提示含核心句保留或押韵改写等作词指令；删除这些非声音要求，保留声音与编排方向。")
            if contains_lyrics(state["draft"].get("music_prompt", ""), state["draft"].get("lyrics")):
                issues.append("音乐提示包含歌词正文；删除正文或核心句的引用，歌词由独立lyrics参数传递。")
            prompt_chars = len(state["draft"].get("music_prompt", ""))
            if prompt_chars > MAX_MUSIC_PROMPT_CHARS:
                issues.append(f"完整音乐提示超过1024字符，当前{prompt_chars}，至少减少{prompt_chars - MAX_MUSIC_PROMPT_CHARS}字符；"
                              "精简音乐简报，不截取前缀交付；歌词问题按其反馈修改。")
                issues.extend(music_brief_issues(state["plan"].get("music_brief", {})))
        unchanged_review_input = (not issues and state["version"] >= 5
            and previous_review.get("passed") is False and isinstance(previous_hash, str)
            and previous_hash == _review_payload_hash(state))
        if unchanged_review_input:
            language = state["input"]["direction"].get("interface_language", "zh")
            issues = [_UNCHANGED_REVIEW_COPY.get(language, _UNCHANGED_REVIEW_COPY['zh']),
                      *previous_review.get("issues", [])]
        elif pending_text:
            lyric_issues.extend(item["issue"] for item in pending_text)
            issues.extend(item["issue"] for item in pending_text)
        record_check(state, "rules", {"passed": not bool(issues), "issues": list(dict.fromkeys(issues))})
        if unchanged_review_input:
            state["review"] = {**previous_review, "passed": False, "issues": list(dict.fromkeys(issues))}
            if state.get("unchanged_lyric_recovery_v1") is True and lyric_repair:
                state["unchanged_lyric_repair_hash_v1"] = _review_payload_hash(state)
            return "planning_generation", False
        if (issues and music_issues and not lyric_issues and state["version"] >= 5
                and state.get("early_quality_review_v1") is True
                and not state.get("early_quality_review_used_v1") and not previous_review
                and state["input"]["target"] == "all" and not state["input"].get("previous_draft")
                and state["draft"].get("music_mode") == "lyrics"):
            core = state["input"]["direction"].get("lyric_message", "")
            if (not contains_lyrics(state["draft"].get("music_prompt", ""), state["draft"].get("lyrics"))
                    and not contains_lyric_instructions(state["draft"].get("music_prompt", ""))
                    and core and lyric_message_observation(state["draft"], core)["occurrences"]
                    and not any(char.isalnum() for char in lyric_language_body(state["draft"], core))):
                # Judge this sketch before polishing music; final rules still apply.
                state["early_quality_review_used_v1"] = True
                return "review_craft", False
        if issues:
            # Apply deterministic requirements before spending a review call.
            # A music rule failure must not erase the still-unedited lyric task.
            # Reconsider both in the next writer call; final review remains independent.
            carried = (pending["issues"] if pending and music_issues
                       and state["version"] >= 5 and state["input"]["target"] == "all" else [])
            state["review"] = {"passed": False, "issues": list(dict.fromkeys([*carried, *issues])),
                               "repair_music_only": not bool(lyric_issues or carried)}
            if pending_text:
                state["review"]["text_rejections_v1"] = pending_text
            if state['version'] >= 5 and state['input']['target'] == 'all' and lyric_issues and not lyric_order_issues and not carried:
                # Prioritize lyric feedback while retaining the author's whole-song scope.
                state["review"]["repair_lyrics_only"] = True
            if state["version"] >= 5:
                state["review"]["review_payload_hash_v1"] = _review_payload_hash(state)
            core_issues = lyric_message_presence_issues(
                state["draft"], state["input"]["direction"].get("lyric_message", ""))
            if (state["version"] == 5 and state.get("unchanged_lyric_recovery_v1") is True
                    and state["input"]["target"] == "all" and previous_bound
                    and previous_review.get("passed") is False
                    and core_issues and issues == previous_review.get("issues") == core_issues
                    and previous_lyrics == state["draft"].get("lyrics")):
                state["unchanged_core_repair_hash_v1"] = state["review"]["review_payload_hash_v1"]
            return "planning_generation", False
        if state["version"] >= 5:
            return "review_craft", False
        if state["version"] == 4:
            stage = ("review_facts" if state["draft"].get("music_mode") == "lyrics"
                     and state["input"]["target"] != "prompt" else "review_craft")
        else:
            stage = "review_facts" if state["version"] == 3 else "review"
        return stage, False
    if stage == "review_facts" and result["passed"]:
        state["fact_review"] = result
        return "review_craft", False
    if stage in {"review", "review_facts", "review_craft"}:
        if stage == "review_craft" and state["version"] >= 5:
            lyric_order_issues.extend(rewrite_issues(state))
            lyric_order_issues.extend(revision_noop_issues(state))
            lyric_order_issues.extend(lyric_rule_issues(
                state["draft"], state["input"]["direction"], state["input"]["target"],
                lyric_language(state), state["input"].get("user_instruction", "")))
        if lyric_order_issues:
            result = {**result, "passed": False,
                      "issues": list(dict.fromkeys([*result.get("issues", []), *lyric_order_issues])),
                      "repair_music_only": False}
            if lyric_repair:
                # The author requested a whole song; do not trap changed lyrics in the old musical form.
                result.pop("repair_lyrics_only", None)
        # Internal review may see a longer complete brief. Never publish it as
        # a final Mureka prompt, even if a model approval misses the budget.
        if stage == "review_craft" and state["version"] >= 4 and state["input"]["target"] != "lyrics":
            deterministic_issues = (music_rule_issues(state["draft"], state.get("plan", {}).get("music_brief", {}),
                                     user_instruction=state["input"].get("user_instruction", ""), language=lyric_language(state),
                                     instruments=state.get('music_instruments'))
                                    if state["version"] >= 5 else music_brief_issues(
                                        state.get("plan", {}).get("music_brief", {}), enforce_budget=False))
            if deterministic_issues:
                if state["version"] >= 5 and result["passed"] and not lyric_order_issues:
                    result = {**result, "repair_music_only": True}
                result = {**result, "passed": False,
                          "issues": list(dict.fromkeys([*result.get("issues", []), *deterministic_issues]))}
                result.pop("repair_lyrics_only", None)
        if result["passed"] and len(state.get("draft", {}).get("music_prompt", "")) > MAX_MUSIC_PROMPT_CHARS:
            result = {**result, "passed": False, "issues": ["完整音乐提示超过1024字符，请精简后重新审核，不能截取前缀交付。"]}
        if stage == "review_craft" and state["version"] == 3:
            facts = state.get("fact_review")
            if not facts or not facts["passed"]:
                raise AgentProviderError("invalid_agent_stage", uncertain=True)
            result = {**result, "fact_checks": facts["fact_checks"]}
        if stage == "review_craft" and state["version"] >= 5 and not result["passed"]:
            for item in result.get("text_rejections_v1", []):
                item["hash"] = text_rejection_hash(state, include_title=item["include_title"])
        state.pop("lyric_feedback_pending", None)
        if (stage == "review_craft" and state["version"] >= 5
                and state["input"]["target"] == "all" and not result["passed"]):
            lyric_feedback = [issue for issue in result.get("issues", [])
                              if isinstance(issue, str) and issue.startswith("歌词：")]
            if lyric_feedback:
                state["lyric_feedback_pending"] = {"key": _lyric_feedback_key(state), "issues": lyric_feedback}
        state["review"] = ({**result, "review_payload_hash_v1": _review_payload_hash(state)}
                           if stage == "review_craft" and state["version"] >= 5 and not result["passed"] else result)
        record_check(state, "quality", result)
        if result.get("requires_scope_edit"):
            raise AgentProviderError("agent_revision_scope_conflict")
        if result["passed"]:
            return "completed", False
        if result.get("requires_author_edit"):
            raise AgentProviderError("agent_preserved_content_requires_edit")
        max_rounds = MAX_PLAN_ROUNDS if state["version"] >= 4 else (2 if state["version"] == 3 else 3)
        if state["planning_round"] >= max_rounds:
            raise AgentProviderError("agent_review_exhausted")
        return "planning_generation", False
    raise AgentProviderError("invalid_agent_stage", uncertain=True)


def check_call_budget(stage: str, state: dict, calls: int):
    version = state.get("version", 2)
    limit = MAX_STAGE_CALLS_V5 if version >= 5 else (MAX_STAGE_CALLS_V4 if version == 4 else MAX_STAGE_CALLS)
    if version >= 5 and (state.get("scope_refresh_pending") or state.get("scope_after_answers")):
        limit += 1
    if calls >= limit:
        raise AgentProviderError("agent_call_limit")
    if stage == "planning_generation":
        max_rounds = MAX_PLAN_ROUNDS if state["version"] >= 4 else (2 if state["version"] == 3 else 3)
        if state["planning_round"] >= max_rounds:
            raise AgentProviderError("agent_review_exhausted")
