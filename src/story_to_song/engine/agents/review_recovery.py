"""Recognize an empty reviewer response without inventing a verdict."""
import json
import unicodedata

from story_to_song.engine.json_text import require_json_text
from .prosody import review_scope

KEY = "review_output_repair"
USED_KEY = "review_output_repair_used"
INSTRUCTIONS = (
    "请对当前作品完成完整、独立的审核。给出实际检查结论；拒绝时提供本轮契约要求的具体问题与证据。"
    "不能用占位文字或空问题列表代替审核，也不能把响应格式问题当作作品缺陷。"
    "只审核本轮范围，不修改作品、不扩大授权；判断仍以作者要求与实际正文为准。"
)


def is_empty_review(payload, value):
    if (payload.get("version") != 5 or not isinstance(value, dict)
            or set(value) != {"passed", "craft_checks", "issues", "rhyme_claims", "suggestions"}
            or type(value["passed"]) is not bool
            or value["issues"] != [] or value["rhyme_claims"] != [] or value["suggestions"] != []):
        return False
    mode = payload.get("context", {}).get("draft", {}).get("music_mode")
    target = payload.get("input", {}).get("target")
    if mode not in {"lyrics", "instrumental"} or target not in {"all", "lyrics", "prompt"}:
        return False
    checks = value["craft_checks"]
    if not isinstance(checks, dict) or set(checks) != {"lyrics", "music_prompt"}:
        return False
    scope = review_scope({"music_mode": mode}, target)
    if not any(scope.values()):
        return False
    for area, active in scope.items():
        check = checks[area]
        if not active:
            if check is not None:
                return False
        else:
            if (not isinstance(check, dict) or set(check) != {"passed", "note"}
                    or check["passed"] is not value["passed"] or not isinstance(check["note"], str)
                    or not 1 <= len(check["note"]) <= 1600):
                return False
            note = check["note"]
            if value["passed"] is False:
                if note.strip().casefold() != "placeholder":
                    return False
            elif not all(char in " \t\r\n" or unicodedata.category(char)[0] in {"P", "Z"}
                         for char in note):
                return False
    return True


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate review field")
        result[key] = value
    return result


def recoverable_review(payload, raw):
    if not isinstance(raw, str) or not 1 <= len(raw) <= 64_000:
        return False
    try:
        value = json.loads(raw, object_pairs_hook=_unique_object)
        require_json_text(value)
    except (ValueError, TypeError, UnicodeError):
        return False
    return is_empty_review(payload, value)
