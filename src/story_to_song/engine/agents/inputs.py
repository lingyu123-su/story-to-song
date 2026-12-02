"""User input envelope, kept separate from stage instructions and runtime."""

import json
from story_to_song.engine.json_text import require_json_text
from .contracts import Clarification, MAX_LYRIC_OUTLINE_CHARS, require_text_content
from .fidelity import personal_response_sources
from .prompts import ROOT, INTERVIEW_OUTPUT_LANGUAGE


_RESPONSE_QUESTION_COPY = {
    'zh': {
        'titles': ('这个瞬间，你更想对自己说什么？', '这个瞬间，你更想留下什么心意？'),
        'help': '选择贴近真实感受的一项，或用自己的话补充；也可以按现有素材继续。',
        'self': ('我想对自己说：走到这里的自己，值得被认真对待。', '我想把这个瞬间留下，不急着要求自己给出答案。'),
        'someone': ('我想把这个瞬间认真留下，让这份记忆被听见。', '我想表达自己的珍重，让这份心意被听见。'),
    },
    'en': {
        'titles': ('In this moment, what would you like to say to yourself?', 'What would you like this moment to express?'),
        'help': 'Choose what feels true, add your own words, or continue with what you shared.',
        'self': ('I want to tell myself: I deserve care after coming this far.', 'I want to keep this moment, without needing an answer right now.'),
        'someone': ('I want to keep this moment and let this memory be heard.', 'I want to express how much this means to me.'),
    },
    'fr': {
        'titles': ('En cet instant, que souhaitez-vous vous dire ?', 'Que souhaitez-vous exprimer à travers cet instant ?'),
        'help': 'Choisissez ce qui vous ressemble, ajoutez vos mots ou continuez avec les éléments déjà partagés.',
        'self': ('Je veux me dire : mon chemin mérite d’être reconnu avec bienveillance.', 'Je veux garder cet instant, sans devoir trouver une réponse tout de suite.'),
        'someone': ('Je veux garder cet instant et donner une voix à ce souvenir.', 'Je veux exprimer combien cela compte pour moi.'),
    },
    'ru': {
        'titles': ('Что вам хочется сказать себе в этот момент?', 'Какие чувства вам хочется выразить в этот момент?'),
        'help': 'Выберите близкий вам вариант, добавьте свои слова или продолжите с уже рассказанным.',
        'self': ('Я хочу сказать себе: пройденный путь заслуживает бережного отношения.', 'Я хочу сохранить этот момент, не требуя от себя немедленного ответа.'),
        'someone': ('Я хочу сохранить этот момент и дать этому воспоминанию прозвучать.', 'Я хочу выразить, как много это для меня значит.'),
    },
    'ja': {
        'titles': ('この瞬間、自分にどんな言葉をかけたいですか？', 'この瞬間、どんな気持ちを伝えたいですか？'),
        'help': '気持ちに近いものを選ぶか、自分の言葉を添えてください。今の内容のまま進むこともできます。',
        'self': ('ここまで歩んできた自分を、大切にしたい。', '今は答えを急がず、この瞬間を残しておきたい。'),
        'someone': ('この瞬間を大切に残し、思い出を音にしたい。', '自分がどれほど大切に思っているかを伝えたい。'),
    },
    'ko': {
        'titles': ('이 순간, 자신에게 어떤 말을 건네고 싶나요?', '이 순간, 어떤 마음을 전하고 싶나요?'),
        'help': '마음에 가까운 항목을 고르거나 직접 적어 주세요. 지금 나눈 내용으로 계속할 수도 있어요.',
        'self': ('여기까지 온 나 자신을 소중히 대하고 싶어요.', '지금 당장 답을 찾으려 하지 않고 이 순간을 남기고 싶어요.'),
        'someone': ('이 순간을 소중히 남겨, 이 기억을 음악으로 들려주고 싶어요.', '얼마나 소중히 여기는지 제 마음을 전하고 싶어요.'),
    },
}


def personal_response_question(direction: dict) -> dict:
    copy = _RESPONSE_QUESTION_COPY.get(direction.get('interface_language'), _RESPONSE_QUESTION_COPY['zh'])
    recipient = 'self' if direction.get('recipient') == 'self' else 'someone'
    return {'id': 'q1', 'title': copy['titles'][0 if recipient == 'self' else 1], 'help': copy['help'],
            'options': [{'value': f'option_{code}', 'label': label}
                        for code, label in zip(('a', 'b'), copy[recipient])]}


def render_user_input(payload: dict, stage: str | None = None) -> str:
    if stage == "planning_generation" and "unchanged_core_recovery_v1" in payload.get("context", {}):
        payload = {**payload, "context": {key: value for key, value in payload["context"].items()
                                         if key != "unchanged_core_recovery_v1"}}
    if stage == "planning_generation" and payload.get("context", {}).get("planning_format_repair"):
        from .format_repair import checked
        flag = checked(payload)
        return json.dumps({"author_settings": payload.get("input", {}).get("direction", {}),
                           "received_object": flag["source"]}, ensure_ascii=False, separators=(",", ":"))
    if stage in {"interview_guided", "interview_guided_summary"} or stage == "interview_summary_check" and payload.get("context", {}).get("guided_flow"):
        rows = payload["input"]["answers"]
        source = {"direction": payload["input"]["direction"], "answers": [
            {"id": row["id"], "phase": row.get("_guided_phase", "seed"), "question": row.get("question", ""),
             "text": row.get("text", ""), "option": row.get("option", "")}
            for row in rows]}
        context = payload.get("context", {})
        if stage in {"interview_guided", "interview_summary_check"}:
            from .interview.guided import evidence_units
            units = evidence_units(rows)
            source["answers"] = [{"id": row["id"], "phase": row.get("_guided_phase", "seed"), "question": row.get("question", ""),
                **{field + "_units": [{"id": unit["id"], "text": unit["text"]} for unit in units
                    if unit["answer_id"] == row["id"] and unit["field"] == field]
                   for field in ("text", "option")}} for row in rows]
        if stage == "interview_summary_check":
            data, template = {"source": source, "brief": context["summary_candidate"]["reason"]}, "interview_summary_check_input.md"
        else:
            data, template = {"input": source}, "interview_guided_input.md"
            if stage == "interview_guided":
                data["previous_coverage"] = context.get("previous_coverage", {})
                if context.get("guided_output_issue"):
                    from .interview.guided import PHASES
                    issue = context["guided_output_issue"]
                    if (not isinstance(issue, dict) or issue.get("kind") not in {
                            "missing_required_material", "question_targets_answered_field"}
                            or not isinstance(issue.get("missing_fields"), list)
                            or any(field not in PHASES for field in issue["missing_fields"])
                            or issue.get("answered_field") not in (None, *PHASES)):
                        raise ValueError("invalid_guided_output_issue")
                    data["output_correction"] = {key: issue[key] for key in ("kind", "missing_fields", "answered_field") if key in issue}
            if context.get("summary_fidelity_findings"):
                from .interview.summary_check import summary_findings
                candidate = context["summary_candidate"]["reason"]
                data["rejected_brief"] = candidate
                data["fidelity_findings"] = summary_findings({"acceptable": False, "findings": context["summary_fidelity_findings"]}, candidate, rows)
                from .interview.text_repair import text_repair_targets
                targets = text_repair_targets(payload) if stage == 'interview_guided_summary' else []
                if targets:
                    data['patch_targets'] = [{k: value for k, value in item.items() if k not in {'start', 'end'}} for item in targets]
                    data.pop('fidelity_findings')
            if stage == "interview_guided_summary" and context.get("summary_format_error"):
                if context["summary_format_error"] != "truncated_interview_summary":
                    raise ValueError("invalid_summary_format_error")
                data["rejected_brief"] = context["summary_candidate"]["reason"]
                data["format_error"] = context["summary_format_error"]
        return (ROOT / template).read_text(encoding="utf-8").replace("{payload}", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    # Replace only the template's placeholder: braces inside stories remain inert.
    checking_summary = stage == "interview_summary_check"
    if checking_summary:
        stage = "interview_summary"
    source_answers = payload.get("input", {}).get("answers", [])
    if stage == "interview_material":
        from .interview.review import review_selection, scene_material
        supplied = payload.get("input", {})
        review = payload.get("context", {}).get("review", {})
        answers = supplied.get("answers", [])
        if review_selection(review, answers):
            material = {"selected_material": scene_material(review, answers),
                        "source_choice": {"mode": ("adopt", "own", "combine")[review_selection(review, answers)[0]]}}
        else:
            rows = []
            for row in answers:
                item = {"written_text": row.get("text", "")}
                if row.get("_option_kind") == "experience" and row.get("option"):
                    item["confirmed_choice"] = row["option"]
                if item["written_text"].strip() or item.get("confirmed_choice"):
                    rows.append(item)
            material = {"material": rows}
        from .interview.review import literal_quote
        sources = {row["id"]: row for row in answers}
        evidence = []
        selected_sources = {}
        for item in review.get("emotion", []):
            row = sources.get(item["answer_id"], {})
            quote = literal_quote(item["quote"], row)
            if quote is not None:
                evidence.append({"answer_id": item["answer_id"], "quote": quote})
                selected_sources[item["answer_id"]] = {key: row[key] for key in ("text", "option", "_option_kind", "_preference_focus", "_source_choice") if key in row}
        material["emotion_evidence"] = evidence
        material["emotion_sources"] = selected_sources
        return (ROOT / "interview_material_input.md").read_text(encoding="utf-8").replace(
            "{payload}", json.dumps(material, ensure_ascii=False, separators=(",", ":")))
    if stage and stage.startswith("interview_"):
        from story_to_song.engine.creations.direction import default_recipient_name
        from .interview.questions import MUSIC_QUESTIONS, SOURCE_QUESTIONS, SOURCE_MODES
        from .interview.review import review_selection, scene_material
        supplied = payload.get("input", {})
        direction = supplied.get("direction", {})
        if direction.get("recipient_name") == default_recipient_name(direction.get("relationship"), direction.get("interface_language", "zh")):
            # Generic salutations such as "you" are not a participant's name.
            supplied = {**supplied, "direction": {**direction, "recipient_name": ""}}
        music_titles = {question[0] for question in MUSIC_QUESTIONS.values()}
        source_titles = {question[0] for question in SOURCE_QUESTIONS.values()}
        review = payload.get("context", {}).get("review", {})
        review = review if isinstance(review, dict) else {}
        selection = review_selection(review, supplied.get("answers", []))
        answers = []
        for row in supplied.get("answers", []):
            item = {key: row[key] for key in ("id", "option", "text") if key in row}
            if row.get("question") in music_titles:
                item["question_role"] = "music_expectations"
            elif row.get("question") in source_titles or "_source_choice" in row:
                item["question_role"] = "source_choice"
            elif row.get("_option_kind") == "preference" and row.get("_preference_focus") in ("emotion", "music_expectations"):
                item["question_role"] = row["_preference_focus"]
            if item.get("option"):
                item["option_role"] = {"music_expectations": "music_preference", "source_choice": "source_preference", "emotion": "expression_preference"}.get(item.get("question_role"), "guidance")
                if row.get("_option_kind") in {"experience", "preference"} and "question_role" not in item:
                    item["option_role"] = "confirmed_experience" if row["_option_kind"] == "experience" else "expression_preference"
            answers.append(item)
        supplied = {**supplied, "answers": answers}
        if selection:
            supplied["source_choice"] = {"mode": SOURCE_MODES[selection[0]], "answer_id": selection[1]}
            if stage in {"interview_review", "interview_question", "interview_summary"}:
                supplied["scene_material"] = scene_material(review, payload["input"]["answers"])
                if stage == "interview_summary":
                    supplied["intentions_music_and_boundaries_source"] = supplied.pop("answers")
        payload = {**payload, "input": supplied}
    if stage == "interview_summary":
        # Summarize the author once, not the reviewer's paraphrase of the author.
        original_context = payload.get("context", {})
        if checking_summary:
            return (ROOT / "interview_summary_check_input.md").read_text(encoding="utf-8").replace(
                "{payload}", json.dumps({"source": payload["input"], "brief": original_context["summary_candidate"]["reason"]},
                                        ensure_ascii=False, separators=(",", ":")))
        repair = payload.get("context", {}).get("summary_repair") is True
        context = {"summary_repair": True} if repair else {}
        if repair and payload["context"].get("summary_issue") == "draft_interview_summary":
            context["summary_issue"] = "draft_interview_summary"
        if repair and payload["context"].get("summary_boundary_repair"):
            from .interview.summary import boundary_repair_targets
            context["boundary_targets"] = boundary_repair_targets(payload["context"]["summary_boundary_repair"],
                                                          source_answers)
        if original_context.get("summary_fidelity_findings"):
            from .interview.summary_check import summary_findings
            candidate = original_context["summary_candidate"]["reason"]
            findings = summary_findings({"acceptable": False, "findings": original_context["summary_fidelity_findings"]},
                                        candidate, source_answers)
            context.update(rejected_brief=candidate, fidelity_findings=findings)
        payload = {**payload, "context": context}
    elif stage == "interview_review":
        # Assess the supplied material, not whether an old generated question was answered.
        context = {key: value for key, value in payload.get("context", {}).items() if key != "previous_question"}
        if "review" in context:
            # Bindings are enforced by code; the model receives selected literal scenes.
            context["review"] = {key: value for key, value in context["review"].items() if key != "source_bindings"}
        payload = {**payload, "context": context}
    elif stage == "interview_question":
        context = payload.get("context", {})
        focus = context.get("review", {}).get("next_focus")
        previous = context.get("previous_question") or {}
        # The reviewer chooses a gap; its guesses are not additional author facts.
        payload = {**payload, "context": {"review": {"next_focus": focus} if focus else {},
                   "previous_question": {"title": previous["title"]} if previous.get("title") else None}}
    template = "interview_input.md" if stage and stage.startswith("interview_") else "user_input.md"
    if stage == "interview_question":
        template = "interview_question_input.md"
    rendered = (ROOT / template).read_text(encoding="utf-8").replace(
        "{payload}", json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
    )
    if stage and stage.startswith("interview_"):
        language = payload.get("input", {}).get("direction", {}).get("interface_language", "zh")
        rendered += "\n" + INTERVIEW_OUTPUT_LANGUAGE.get(language, INTERVIEW_OUTPUT_LANGUAGE["zh"])
    return rendered


def select_personal_response_evidence(result: dict, source: dict, version: int) -> str:
    """Bind a literal quote consistently with response anchors, not infer feelings."""
    sources = personal_response_sources(source)
    core = source.get('original_lyric_message', source["direction"].get("lyric_message", ""))

    def eligible(text):
        comparable = text.strip().rstrip("。.!！?？；;").strip() if version >= 5 else text
        return bool(text and comparable not in core and any(text in original for original in sources))

    def variants(text):
        return [text, text.rstrip("。.!！?？；;")] if version >= 5 else [text]

    primary = next((text for text in variants(result["personal_response_evidence"]) if eligible(text)), "")
    responses = [text for fact in result["facts"]
                 if version >= 5 and isinstance(fact, dict) and fact["kind"] == "response"
                 for text in variants(fact["text"]) if eligible(text)]
    confirmed = personal_response_sources({"supplements": source.get("supplements", [])})
    # Keep accepted author choices even when the model's anchor list is incomplete.
    if primary and (not responses
                    or any(primary in text or text in primary for text in responses)
                    or any(primary in text for text in confirmed)):
        return primary
    return responses[0] if responses else primary


def previous_lyric_outline(state: dict) -> str:
    """Read bounded creative metadata, never author evidence or instructions."""
    if not isinstance(state, dict):
        return ""
    plan = state.get("plan")
    text = (plan.get("lyric_outline") if isinstance(plan, dict) else None) or state.get("previous_lyric_outline")
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_LYRIC_OUTLINE_CHARS:
        return ""
    try:
        require_json_text(text)
        require_text_content(text)
    except ValueError:
        return ""
    return text


def validate_answers(questions: list, answers: list) -> list[dict]:
    validated_questions = Clarification.model_validate({"questions": questions}).questions
    if not isinstance(answers, list) or len(answers) != len(validated_questions):
        raise ValueError("incomplete answers")
    by_id = {}
    for answer in answers:
        if not isinstance(answer, dict) or set(answer) != {"question_id", "option", "text"}:
            raise ValueError("invalid answer")
        question_id = answer["question_id"]
        if not isinstance(question_id, str) or question_id in by_id:
            raise ValueError("duplicate answer")
        by_id[question_id] = answer
    result = []
    for question in validated_questions:
        answer = by_id.get(question.id)
        if not answer:
            raise ValueError("missing answer")
        option, text = answer["option"], answer["text"]
        allowed = {item.value for item in question.options} | {"auto", "custom"}
        if not isinstance(option, str) or option not in allowed or not isinstance(text, str) or len(text) > 1000:
            raise ValueError("invalid answer")
        if (option == "custom" and not text.strip()) or (option != "custom" and text):
            raise ValueError("invalid answer text")
        result.append({"question_id": question.id, "option": option, "text": text.strip()})
    return result
