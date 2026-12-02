"""Author-only display of recorded outputs, never raw model reasoning or config."""

from .contracts import MAX_PLAN_ROUNDS

STEP_IDS = ("understanding", "clarification", "writing", "rules", "review", "confirmation")


def display_text(value, limit=3000):
    if not isinstance(value, str):
        return ""
    return value if len(value) <= limit else value[:limit - 10] + "…（展示已缩略）"


def check_json(round_no, source, review):
    checks = review.get("craft_checks") or {}
    labels = {"lyrics": "歌词", "music_prompt": "音乐方向"}
    issues = [f"{labels.get(item.get('area'), '表达')}：{item.get('reason', '')}" if isinstance(item, dict) else item
              for item in review.get("issues", [])[:10]]
    return {
        "round": round_no, "source": source, "passed": review.get("passed") is True,
        "issues": [display_text(item, 2000) for item in issues],
        "suggestions": [display_text(item, 600) for item in review.get("suggestions", [])[:5]],
        "notes": [f"{label}：{display_text(checks[key].get('note'), 1600)}"
                  for key, label in (("lyrics", "歌词"), ("music_prompt", "音乐方向"))
                  if isinstance(checks.get(key), dict)
                  and f"{label}：{checks[key].get('note', '')}" not in issues],
    }


def record_check(state, source, review):
    row = check_json(state["planning_round"], source, review)
    rows = [item for item in state.get("display_checks", [])
            if (item["round"], item["source"]) != (row["round"], source)]
    state["display_checks"] = [*rows, row][-MAX_PLAN_ROUNDS * 2:]


def progress_json(state, stage, status):
    draft_round = state.get("planning_round", 0)
    round_no = min(MAX_PLAN_ROUNDS, draft_round + 1) if stage == "planning_generation" else draft_round
    understanding = state.get("understanding") or {}
    plan = state.get("plan") or {}
    draft = state.get("draft") or {}
    questions, answers = state.get("questions", []), state.get("answers", [])
    sections = []

    def section(key, title, text, limit=8000):
        text = display_text(text, limit)
        if text:
            sections.append({"id": key, "title": title, "text": text})

    section("summary", "读到的心意", understanding.get("summary"), 3000)
    section("response", "你自己的感受与愿望", understanding.get("personal_response_evidence"), 3000)
    section("core_sentence", "你指定保留的歌词核心句", state.get("input", {}).get("direction", {}).get("lyric_message"), 1000)
    kinds = {"moment": "瞬间", "response": "感受", "background": "理解背景", "constraint": "写作要求"}
    anchors = []
    for item in understanding.get("facts", [])[:12]:
        text = display_text(item.get("text") if isinstance(item, dict) else item, 600)
        label = kinds.get(item.get("kind"), "素材") if isinstance(item, dict) else "素材"
        if text:
            anchors.append(f"{label} · {text}")
    section("anchors", "模型整理的创作素材", "\n\n".join(anchors))
    section("ambiguities", "理解时识别出的待补充点", "\n\n".join(
        display_text(item, 600) for item in understanding.get("ambiguities", [])[:12]))
    answer_by_id = {item["question_id"]: item for item in answers}
    supplements = []
    for question in questions[:5]:
        answer = answer_by_id.get(question["id"])
        if not answer:
            value = "等待你补充"
        elif answer["option"] == "custom":
            value = display_text(answer["text"], 1000)
        elif answer["option"] == "auto":
            value = "按现有素材决定"
        else:
            value = next((item["label"] for item in question["options"] if item["value"] == answer["option"]), "")
        supplements.append(f"{question['title']}\n{value}")
    section("supplements", "补充问题与回答", "\n\n".join(supplements))
    section("outline", "模型写作方案", plan.get("lyric_outline"), 1500)
    section("structure", "段落安排", plan.get("structure"), 800)

    checks = state.get("display_checks", [])[-MAX_PLAN_ROUNDS * 2:]
    if not checks and isinstance(state.get("review"), dict):
        # Old checkpoints have a verdict but no separately recorded rule check.
        checks = [check_json(draft_round, "legacy", state["review"])]
    current = {row["source"]: row for row in checks if row["round"] == round_no}
    stage_index = {"understanding": 0, "clarification": 1, "planning_generation": 2,
                   "review_facts": 4, "review_craft": 4, "review": 4, "completed": 5}.get(stage, 0)
    steps = []
    for index, key in enumerate(STEP_IDS):
        step_status = "complete" if index < stage_index else "pending"
        if index == stage_index:
            step_status = "ready" if status == "succeeded" else ("stopped" if status in {"failed", "unknown"} else "active")
        if key == "clarification" and stage_index > 1 and not questions:
            step_status = "skipped"
        if key in {"rules", "review"} and index < stage_index:
            check = current.get("rules" if key == "rules" else "quality")
            step_status = ("complete" if check["passed"] else "rejected") if check else "unrecorded"
        steps.append({"id": key, "status": step_status})
    return {
        "round": round_no, "draft_round": draft_round, "steps": steps, "sections": sections, "checks": checks,
        "draft": {"lyrics": display_text(draft.get("lyrics"), 5000),
                  "music_prompt": display_text(draft.get("music_prompt"), 4096)},
    }
