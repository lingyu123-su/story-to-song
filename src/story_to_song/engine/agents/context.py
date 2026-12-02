"""Stage-specific private context. Generated content never becomes evidence."""

import hashlib
import json
import unicodedata
import re
from story_to_song.engine.creations.languages import LANGUAGE_NAMES

from .contracts import MusicRepair, response_schema
from .inputs import previous_lyric_outline
from .fidelity import audit_lines, author_sources, check_factual_review, lyric_layout_issues, lyric_observations, lyric_language_body, lyric_rule_issues, lyric_message_presence_issues, lyric_message_observation, source_units
from .music_prompt import music_brief_issues, music_rule_issues, music_prompt_observation, MAX_MUSIC_PROMPT_CHARS, TARGET_MUSIC_BRIEF_CHARS
from .prosody import review_scope
from story_to_song.engine.generations.providers.mureka import (
    contains_lyrics, contains_lyric_instructions, arrangement_entry_issues, vocal_direction_issues,
    lyric_structure_issues, music_prompt_format_issues,
)


STAGE_CONTEXT = {
    "understanding": (),
    "clarification": ("understanding",),
    "planning_generation": ("understanding", "questions", "answers"),
    "review": ("draft", "questions", "answers"),
    "review_facts": ("draft",),
    "review_craft": ("draft",),
}


def _language_in_text(text: str, fallback: str = "zh") -> str:
    han = latin = kana = hangul = cyrillic = 0
    for char in text:
        if char.isascii():
            latin += char.isalpha()
            continue
        name = unicodedata.name(char, "")
        latin += name.startswith("LATIN ") and char.isalpha()
        han += name.startswith(("CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-"))
        kana += name.startswith(('HIRAGANA ', 'KATAKANA '))
        hangul += name.startswith('HANGUL ')
        cyrillic += name.startswith('CYRILLIC ')
    if kana and kana + han > latin + hangul + cyrillic:
        return 'ja'
    if hangul and hangul > latin + han + cyrillic:
        return 'ko'
    if cyrillic and cyrillic > latin + han + hangul:
        return 'ru'
    total = han + latin
    if not total or abs(han - latin) / total < 0.25:
        return fallback
    if han > latin:
        return 'ja' if fallback == 'ja' else 'zh'
    words = set(re.findall(r"[^\W\d_]+", text.casefold()))
    french = len(words & {'je', 'tu', 'nous', 'vous', 'avec', 'pour', 'une', 'les', 'dans', 'que', 'quand', 'mon', 'ma', 'mes', 'ton', 'merci', 'cette', 'souviens'})
    english = len(words & {'the', 'you', 'your', 'with', 'and', 'that', 'was', 'were', 'this', 'thank', 'remember'})
    if french >= 2 and french > english:
        return 'fr'
    return 'fr' if fallback == 'fr' and not english else 'en'


def lyric_language(state: dict) -> str:
    source = state["input"]
    direction = source["direction"]
    selected = direction.get("lyric_language")
    fallback = selected if selected in LANGUAGE_NAMES else direction.get('interface_language', 'zh')
    if selected not in LANGUAGE_NAMES:
        # The author's exact singable line has priority over longer background
        # prose; otherwise follow the language used to describe the moment.
        for text in (direction.get("lyric_message") or "", direction.get("love_moment") or ""):
            inferred = _language_in_text(text, fallback=fallback) if text.strip() else ''
            if inferred:
                fallback = inferred
                break
    if source.get("target") == "prompt" and source.get("previous_draft", {}).get("lyrics"):
        # Prompt-only revisions preserve the author's current lyrics. Keep the
        # generated performance language aligned with that exact text.
        if state["version"] >= 5:
            body = lyric_language_body(source["previous_draft"], direction.get("lyric_message", ""),
                                       direction.get("recipient_name", ""))
        else:
            body = "\n".join(line for line in source["previous_draft"]["lyrics"].splitlines()
                             if not (line.strip().startswith("[") and line.strip().endswith("]")))
        return _language_in_text(body, fallback)
    return fallback


def _answered_questions(questions: list, answers: list) -> list:
    selected = {answer["question_id"]: answer["option"] for answer in answers}
    return [{**question, "help": "", "options": [option for option in question["options"]
                if option["value"] == selected[question["id"]]]}
            for question in questions if selected.get(question["id"]) not in {None, "auto"}]


def stage_payload(stage: str, state: dict) -> dict:
    context = {key: state[key] for key in STAGE_CONTEXT[stage] if key in state}
    if (state["version"] >= 5 and stage == "planning_generation"
            and state["input"]["target"] == "all" and not state.get("review")
            and not state.get("planning_format_repair") and state.get("arrangement_variety")):
        context["arrangement_variety"] = state["arrangement_variety"]
    if (state["version"] >= 5 and stage == "review_craft" and state["input"]["target"] == "all"
            and state.get("arrangement_variety", {}).get("recent_main_combinations")):
        context["recent_main_combinations"] = state["arrangement_variety"]["recent_main_combinations"]
    if state.get('core_translation_v1') is True:
        from .core_translation import original_core, translation_needed
        context['core_translation_v1'] = True
        if state.get('lyric_message_binding'):
            context['lyric_message_translation'] = state['lyric_message_binding']
        elif stage == 'understanding' and translation_needed(state):
            context['core_translation_request'] = {'source': original_core(state), 'language': lyric_language(state)}
    if stage == "understanding" and state["version"] >= 5 and state["input"]["target"] == "lyrics":
        from .contracts import lyric_revision_base
        base = lyric_revision_base({"input":state["input"]})
        if base:
            counts = {}
            context["lyric_sections"] = []
            for i,part in enumerate(base["parts"]):
                counts[part["kind"]] = counts.get(part["kind"],0)+1
                context["lyric_sections"].append({"id":f"s{i+1}","label":part["label"],
                    "kind":part["kind"],"occurrence":counts[part["kind"]]})
            for section in context["lyric_sections"]:
                section["last_of_kind"] = section["occurrence"] == counts[section["kind"]]
            if state.get("scope_refresh_pending"):
                context.update(understanding=state["understanding"],questions=state.get("questions",[]),
                               answers=state.get("answers",[]),scope_refresh_pending=True)
    if state.get("scope_after_answers"):
        context["scope_after_answers"] = True
    if (state["version"] >= 5 and stage == "planning_generation"
            and state["input"]["target"] == "lyrics" and not state.get("plan")):
        outline = previous_lyric_outline(state)
        if outline:
            context["previous_lyric_outline"] = outline
    if state["version"] >= 4 and stage == "planning_generation" and state["input"]["direction"].get("music_mode") != "instrumental":
        context["lyric_language"] = lyric_language(state)
    if stage == "planning_generation" and state.get("review", {}).get("passed") is False:
        # Do not copy supported checks, evidence matrices or old verdicts back
        # into writing. Only the actionable rejection reasons survive.
        context["review"] = {"passed": False, "issues": state["review"]["issues"]}
        if state["version"] >= 5 and state["review"].get("repair_lyrics_only"):
            context["review"]["repair_lyrics_only"] = True
        if (state["review"].get("repair_music_only") or
                (state["version"] >= 5 and state["input"]["target"] == "prompt"
                 and state.get("plan", {}).get("music_brief"))):
            context["review"]["repair_music_only"] = True
        if state["version"] >= 4 and "draft" in state:
            # Edit the actual failed work; never treat its self-report as proof.
            context["revision_draft"] = {key: value for key, value in state["draft"].items()
                                         if key != "understanding"}
            if "fact_checks" in state["review"]:
                rows = audit_lines(state["draft"], include_understanding=False)
                row_text = {row["id"]: row["text"] for row in rows}
                rejected = check_factual_review(state["review"], rows, author_sources(state["input"], state))
                context["review"]["rejected_lines"] = [
                    {"id": line_id, "text": row_text[line_id], "reason": reason}
                    for issue in rejected for line_id, _, reason in [issue.partition("：")]
                    if line_id in row_text
                ]
            if state.get("plan"):
                context["revision_plan"] = {key: state["plan"][key] for key in (
                    "music_mode", "vocal_gender", "music_brief", "structure", "lyric_outline") if key in state["plan"]}
                if state["version"] >= 5 and context["review"].get("repair_music_only") and state["plan"].get("music_brief"):
                    # The compiled prompt duplicates the brief being revised.
                    context["revision_draft"].pop("music_prompt", None)
    if stage in {"review", "review_facts"}:
        context["audit_lines"] = audit_lines(state["draft"])
        if stage == "review_facts" and state["version"] >= 4:
            context["audit_lines"] = audit_lines(state["draft"], include_understanding=False)
    if stage in {"review", "review_craft"}:
        context["layout_issues"] = lyric_layout_issues(state["draft"], state["input"]["target"])
        if stage == "review_craft" and state["version"] >= 5:
            context["lyric_issues"] = lyric_rule_issues(
                state["draft"], state["input"]["direction"], state["input"]["target"],
                lyric_language(state), state["input"].get("user_instruction", ""))
            if review_scope(state["draft"], state["input"]["target"])["lyrics"]:
                context["core_sentence"] = lyric_message_observation(
                    state["draft"], state["input"]["direction"].get("lyric_message", ""))
        context["lyric_observations"] = lyric_observations(state["draft"], language=lyric_language(state))
        if stage == "review_craft" and state["version"] >= 4:
            context["lyric_language"] = lyric_language(state)
            review_music = state["input"]["target"] != "lyrics"
            if state["version"] >= 5:
                if review_music:
                    context["music_prompt_observation"] = music_prompt_observation(
                        state["draft"], state["input"].get("previous_draft"))
                context["music_issues"] = (music_rule_issues(state["draft"], state.get("plan", {}).get("music_brief", {}),
                                           user_instruction=state["input"].get("user_instruction", ""),
                                           language=lyric_language(state), instruments=state.get('music_instruments'))
                                           if review_music else [])
            else:
                context["music_issues"] = (music_brief_issues(
                                           state.get("plan", {}).get("music_brief", {}), enforce_budget=False)
                                           if review_music else [])
                if len(state["draft"]["music_prompt"]) > MAX_MUSIC_PROMPT_CHARS:
                    context["music_issues"].append("最终音乐提示超过1024字符；以完整短句精简重复说明，保留七要素、演唱顺序、声别与语言，不截字或截单词。")
                if review_music:
                    if contains_lyrics(state["draft"]["music_prompt"], state["draft"].get("lyrics")):
                        context["music_issues"].append("音乐提示包含歌词正文或核心句引用；只描述声音，歌词由独立lyrics参数传递。")
                    if contains_lyric_instructions(state["draft"]["music_prompt"]):
                        context["music_issues"].append("音乐提示含核心句保留或押韵改写等作词指令；只保留声音与编排要求，不把作词规则传给音乐模型。")
                    context["music_issues"].extend(arrangement_entry_issues(state["draft"]["music_prompt"]))
                    context["music_issues"].extend(vocal_direction_issues(state["draft"]["music_prompt"],
                        state["draft"]["music_mode"], state["draft"]["vocal_gender"]))
            # Preserve the existing delivery limit even for retained music.
            if state["version"] >= 5 and not review_music and len(state["draft"]["music_prompt"]) > MAX_MUSIC_PROMPT_CHARS:
                context["music_issues"].append("最终音乐提示超过1024字符；以完整短句精简重复说明，保留七要素、演唱顺序、声别与语言，不截字或截单词。")
            context["mandarin_rhyme_applicable"] = context["lyric_language"] == "zh" and any(
                candidates for section in context["lyric_observations"]["sections"]
                for candidates in section["final_candidates"])
    compact = state["version"] >= 5 and stage not in {"review", "review_facts"}
    if compact:
        if stage == "review_craft":
            supplied = author_sources(state["input"], {})
            context["author_sources"] = [text for text in author_sources(state["input"], state)
                                         if text not in supplied]
    else:
        context["author_sources"] = author_sources(state["input"], state)
    if stage in {"review", "review_craft"}:
        # Show the work and its observations before the writer's self-report.
        # The report is still reviewed, but can never establish its own truth.
        if state["version"] < 4:
            context["plan"] = state["plan"] if "plan" in state else {}
        elif stage == "review_craft":
            # A quality verdict is about the text and musical directions.
            # The writer's explanation cannot excuse awkward delivered lines.
            context["draft"] = {key: value for key, value in state["draft"].items()
                                if key != "understanding"}
            if state["version"] >= 5 and state["input"]["target"] == "lyrics":
                context["draft"].pop("music_prompt", None)
    source = state["input"]
    # Internal lyric feedback must not lock whole-song creation to the old musical form.
    if state["version"] >= 5:
        # Options and help are model proposals, not author material. Keep the
        # saved checkpoint intact; project only answers for every model stage.
        if "questions" in context:
            context["questions"] = _answered_questions(context["questions"], context.get("answers", []))
        if "supplements" in source:
            source = {**source, "supplements": [{**supplement, "questions": _answered_questions(
                supplement.get("questions", []), supplement.get("answers", []))}
                for supplement in source["supplements"]]}
    if stage in {"review_facts", "review_craft"}:
        # Author revisions provide a comparison, never factual evidence or a
        # writer's self-report. Legacy/source reviewers keep their old input.
        previous = source.get("previous_draft") or {}
        source = {key: value for key, value in source.items() if key != "previous_draft"}
        if stage == "review_craft" and state["version"] >= 5 and previous:
            scope = review_scope(state["draft"], source["target"])
            reference = {key: value for key, value in previous.items() if scope.get(key)}
            if reference:
                source["previous_draft"] = reference
    if compact or (stage == "review_craft" and state["version"] >= 4):
        source = {**source, "direction_labels": {
            key: value for key, value in source.get("direction_labels", {}).items()
            if key not in {"love_moment", "lyric_message", "recipient_name"}
        }}
    if stage == "review_facts":
        context["source_units"] = source_units(context["author_sources"])
        context["draft"] = {key: value for key, value in state["draft"].items()
                            if key != "music_prompt"}
    previous = source.get("previous_draft") or {}
    if (state["version"] >= 5 and stage == "planning_generation" and previous.get("lyrics")
            and previous["lyrics"] == context.get("revision_draft", {}).get("lyrics")
            and (context.get("understanding", {}).get("edit_sections") is None
                 or context.get("answers") and not context.get("scope_after_answers"))):
        # Keep the latest work once; distinct author/model drafts still coexist.
        source = {**source, "previous_draft": {key: value for key, value in previous.items() if key != "lyrics"}}
    if stage == "review_craft" and state["version"] >= 5:
        from .review_evidence import evidence_for_review, lyric_edit_scope_for_review
        evidence = evidence_for_review(state["draft"], source["target"])
        if evidence:
            context["review_evidence_v1"] = evidence
            context["text_review_dependencies_v1"] = True
        edit_scope = lyric_edit_scope_for_review(state)
        if edit_scope is not None:
            context["lyric_edit_scope"] = edit_scope
    if stage == "review_craft" and state["version"] == 5 and state.get("review_output_repair") is True:
        context["review_output_repair"] = True
    payload = {"version": state["version"], "input": source, "context": context}
    if (state["version"] >= 5 and state["input"]["target"] == "lyrics"
            and state.get("understanding",{}).get("rewrite_all")
            and (not state.get("answers") or state.get("scope_after_answers"))):
        if stage == "planning_generation":
            # A fresh version uses author material and fixed musical form, not the old words as its writing base.
            payload["input"] = {**source,"previous_draft":{key:value for key,value in source["previous_draft"].items() if key != "lyrics"}}
            context["rewrite_all"] = True
            context.pop("previous_lyric_outline",None)
        elif stage == "review_craft":
            from .lyrics import rewrite_observation
            context["rewrite_observation"] = rewrite_observation(
                state["input"]["previous_draft"]["lyrics"],state["draft"]["lyrics"],
                state["input"]["direction"].get("lyric_message", ""))
    if (stage == "planning_generation" and state["version"] >= 5
            and issubclass(response_schema(stage, payload), MusicRepair)):
        context.pop("understanding", None)
        if "revision_plan" in context:
            context["revision_plan"].pop("lyric_outline", None)
        # Count the retained source, before its duplicate prompt is projected out.
        current = (state.get("draft") if context.get("revision_draft") else source.get("previous_draft")) or {}
        context["music_repair_budget"] = {
            "counting": "Unicode characters including spaces and punctuation",
            "brief_target_chars": TARGET_MUSIC_BRIEF_CHARS,
            "final_prompt_max_chars": MAX_MUSIC_PROMPT_CHARS,
            "current_final_prompt_chars": len(current.get("music_prompt", "")) if current.get("music_prompt") else None,
        }
    if (stage == "planning_generation" and state["version"] >= 5
            and "music_repair_budget" in context and state.get("review", {}).get("repair_music_only") is True):
        from .music_prompt import instrument_name_issues, instrument_role_issues, instrument_layering_issues
        for flag, findings in (
            ("format_only", music_prompt_format_issues(state["draft"].get("music_prompt", ""))),
            ("timeline_only", lyric_structure_issues(state["draft"].get("music_prompt", ""),
                                                     state["draft"].get("lyrics"), check_coverage=True)),
            ("instrument_names_only", instrument_name_issues(state.get("music_instruments"))),
            ("instrument_roles_only", [*instrument_role_issues(state.get("music_instruments")),
                                       *instrument_layering_issues(state.get("music_instruments"))]),
        ):
            if findings and state["review"].get("issues") == findings:
                context["music_repair_budget"][flag] = True
    checks = state.get("review", {}).get("craft_checks") or {}
    if (stage == "planning_generation" and state["version"] >= 5
            and state.get("compact_lyric_repair_v1") is True and state["input"]["target"] == "all"
            and state.get("review", {}).get("passed") is False
            and state["review"].get("repair_lyrics_only") is True
            and not state["review"].get("repair_music_only")
            and (checks.get("lyrics") or {}).get("passed") is False
            and (checks.get("music_prompt") or {}).get("passed") is True
            and state.get("draft", {}).get("music_mode") == "lyrics"
            and state.get("plan", {}).get("music_brief")):
        from .review_evidence import text_rejection_hash
        core = state["input"]["direction"].get("lyric_message", "")
        core_only_rebuild = bool(core
            and lyric_message_observation(state["draft"], core)["occurrences"]
            and not any(char.isalnum() for char in lyric_language_body(state["draft"], core))
            and any(item.get("include_title") is False and item.get("hash") ==
                    text_rejection_hash(state, include_title=False)
                    for item in state["review"].get("text_rejections_v1", [])))
        if core_only_rebuild:
            # The rejected sketch has no original text to anchor a lyric-only form.
            context["review"].pop("repair_lyrics_only", None)
        else:
            # Project this writer call only; the author's scope and the full review stay unchanged.
            payload["input"] = {**payload["input"], "target": "lyrics", "previous_draft": {
                key: state["draft"][key] for key in ("music_mode", "vocal_gender")}}
            context["compact_lyric_repair_v1"] = True
            if state.get("explicit_lyric_replan_v1") is True:
                context["explicit_lyric_replan_v1"] = True
            if (state.get("unchanged_lyric_recovery_v1") is True
                    and isinstance(state.get("unchanged_lyric_repair_hash_v1"), str)
                    and state["unchanged_lyric_repair_hash_v1"] == _review_payload_hash(state)):
                context["unchanged_lyric_recovery_v1"] = True
            context["revision_plan"].pop("music_brief", None)
    if (stage == "planning_generation" and state["version"] == 5
            and state.get("unchanged_lyric_recovery_v1") is True
            and state["input"]["target"] == "all"
            and state["input"]["direction"].get("lyric_message")
            and isinstance(state.get("unchanged_core_repair_hash_v1"), str)
            and state["unchanged_core_repair_hash_v1"] == _review_payload_hash(state)
            and state.get("review", {}).get("passed") is False
            and state["review"].get("issues") == lyric_message_presence_issues(
                state["draft"], state["input"]["direction"].get("lyric_message", ""))):
        context["unchanged_core_recovery_v1"] = True
    if stage == "planning_generation" and state.get("planning_format_repair"):
        from .format_repair import checked
        context["planning_format_repair"] = state["planning_format_repair"]
        checked(payload)
    return payload


def _review_payload_hash(state: dict) -> str:
    payload = json.dumps(stage_payload('review_craft', state), ensure_ascii=False,
                         sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()
