"""Bounded display-only projection; never a validated draft or model reasoning."""

from pydantic_core import from_json
from .lyrics import LABELS

LIMITS = {"understanding": 3000, "lyrics": 5000, "music_prompt": 1024, "writing_plan": 1500, "lyric_review": 1500, "music_review": 1500}


def checked_preview(value):
    if not isinstance(value, dict) or set(value) - set(LIMITS):
        raise ValueError("invalid preview")
    if any(not isinstance(text, str) or "\x00" in text or len(text) > LIMITS[key]
           or any(0xD800 <= ord(c) <= 0xDFFF for c in text) for key, text in value.items()):
        raise ValueError("invalid preview")
    return value


def project_preview(text, stage, message, *, revision_base=None, editable=None, interface_language="zh", review_areas=None):
    try:
        data = from_json(text, allow_partial="trailing-strings", cache_strings=False)
    except (ValueError, RecursionError):
        return {}
    if not isinstance(data, dict):
        return {}
    result = {}
    if stage == "review_craft":
        checks = data.get("craft_checks")
        if isinstance(checks, dict):
            for area, field in (("lyrics", "lyric_review"), ("music_prompt", "music_review")):
                if review_areas is not None and not review_areas.get(area):
                    continue
                check = checks.get(area)
                if isinstance(check, dict) and isinstance(check.get("note"), str) and check["note"]:
                    result[field] = check["note"][:1500]
        try:
            return checked_preview(result)
        except ValueError:
            return {}
    message = message if isinstance(message, str) else ""
    summary = data.get("summary" if stage == "understanding" else "understanding")
    if isinstance(summary, str):
        result["understanding"] = summary[:3000]
    sections = data.get("lyrics")
    if (stage == "planning_generation" and isinstance(sections, dict)
            and set(sections) <= {"reason", "sections"}):
        sections = sections.get("sections")
        revision_base, editable = None, None
    if stage == "planning_generation" and isinstance(data.get("lyric_outline"), str):
        result["writing_plan"] = data["lyric_outline"][:1500]
    if stage == "planning_generation" and isinstance(data.get("lyric_outline"), dict):
        from .writing_notes import render_final_notes
        try:
            result["writing_plan"] = render_final_notes(data["lyric_outline"], interface_language)[:1500]
        except ValueError:
            pass
    if stage == "planning_generation" and isinstance(sections, list):
        blocks, verse = [], 0
        for position, section in enumerate(sections[:8]):
            original = (revision_base["parts"][position] if revision_base
                        and position < len(revision_base["parts"]) else None)
            if original and (section is None or editable is not None and position not in editable):
                blocks.append((original["header"]+original["body"]).rstrip())
                continue
            if (not isinstance(section, dict) or not isinstance(section.get("kind"), str)
                    or section["kind"] not in LABELS):
                continue
            label = LABELS[section["kind"]]
            if section["kind"] == "verse":
                verse += 1
                label += f" {verse}"
            if original:
                if section["kind"] != original["kind"]:
                    continue
                label = original["label"][1:-1]
            lines = section.get("lines", [])
            if not isinstance(lines, list):
                continue
            content = [line[:300] if isinstance(line, str) else message
                       for line in lines[:8] if isinstance(line, str)
                       or isinstance(line, dict) and line == {"source": "lyric_message"}]
            if content:
                blocks.append("\n".join([f"[{label}]", *content]))
        result["lyrics"] = "\n\n".join(blocks)[:5000]
    brief = data.get("music_brief")
    if stage == "planning_generation" and isinstance(brief, dict):
        pieces = []
        for key, label in (("genre", "曲风"), ("emotion", "氛围"), ("rhythm", "节奏"),
                           ("vocal", "人声"), ("instruments", "乐器"),
                           ("structure", "编排"), ("production", "声音")):
            value = brief.get(key)
            if key == "instruments" and isinstance(value, list):
                value = "、".join(item["name"][:48] for item in value[:9]
                                 if isinstance(item, dict) and isinstance(item.get("name"), str)
                                 and item["name"])
            if isinstance(value, str) and value:
                pieces.append(f"{label}：{value}")
        result["music_prompt"] = "\n".join(pieces)[:1024]
    try:
        return checked_preview(result)
    except ValueError:
        return {}
