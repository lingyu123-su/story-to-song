"""Bound complete failed content to one structural repair; never rewrite its art."""
from copy import deepcopy
import hashlib
import json
from typing import Annotated

from pydantic import TypeAdapter, ValidationError
from story_to_song.engine.json_text import require_json_text
from .contracts import response_schema, require_text_content

KEY = "planning_format_repair"
MUSIC_FIELDS = {"genre", "emotion", "rhythm", "vocal", "instruments", "structure", "production", "restrictions"}
ROOT_FIELDS = {"song_title", "lyrics", "lyric_outline", "understanding", "music_mode", "vocal_gender", "music_brief"}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate format source field")
        result[key] = value
    return result


def fingerprint(payload):
    clean = deepcopy(payload)
    clean.get("context", {}).pop(KEY, None)
    return hashlib.sha256(json.dumps(clean, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def canonical_field(model, name, value):
    field = model.model_fields[name]
    annotation = Annotated[field.annotation, *field.metadata] if field.metadata else field.annotation
    adapter = TypeAdapter(annotation)
    return adapter.dump_python(adapter.validate_python(value), mode="json")


def prepare(payload, raw, *, stalled=False):
    if payload.get("version") != 5 or not isinstance(raw, str) or len(raw) > 64000:
        return None
    try:
        if stalled:
            from .streaming import JsonRootEnd, MAX_JSON_WHITESPACE_RUN
            stripped = raw.rstrip(" \t\r\n")
            guard = JsonRootEnd()
            guard.feed(raw)
            if (not raw.startswith("{") or not guard.stalled or guard.quoted or guard.depth != 1
                    or len(raw) - len(stripped) <= MAX_JSON_WHITESPACE_RUN
                    or not stripped.endswith(('"', '}', ']', 'null'))):
                return None
            # Only the root brace is missing; never complete a field value.
            raw = stripped + "}"
        source = json.loads(raw, object_pairs_hook=unique_object)
        require_json_text(source)
        if not isinstance(source, dict) or set(source) - ROOT_FIELDS - MUSIC_FIELDS:
            return None
        from .writing_notes import normalize_writing_notes
        source = normalize_writing_notes("planning_generation", payload, source)
        model = response_schema("planning_generation", payload)
        try:
            response_schema("planning_generation", payload, response=source).model_validate(source)
        except ValidationError:
            pass
        else:
            return None  # A valid response is not an excuse to reissue a request.
        candidate = deepcopy(source)
        if "music_brief" in model.model_fields:
            brief = candidate.get("music_brief", {})
            if not isinstance(brief, dict) or set(brief) - MUSIC_FIELDS:
                return None
            brief = deepcopy(brief)
            for key in MUSIC_FIELDS & set(candidate):
                if key in brief and brief[key] != candidate[key]:
                    return None
                brief[key] = candidate.pop(key)
            for item in brief.get("instruments", []):
                if not isinstance(item, dict) or set(item) - {"name", "role", "function"}:
                    return None
                if "function" in item:
                    function = item.pop("function")
                    if not isinstance(function, str) or not isinstance(item.get("role"), str):
                        return None
                    if function != item["role"]:
                        item["role"] += "；" + function
            candidate["music_brief"] = canonical_field(model, "music_brief", brief)
            from .music_prompt import unresolved_music_fields
            if unresolved_music_fields(candidate["music_brief"]):
                return None  # No actual musical directions to preserve.
        candidate = {key: value for key, value in candidate.items() if key in model.model_fields}
        direction = payload.get("input", {}).get("direction", {})
        mode = direction.get("music_mode")
        # Explicit author choices need no model to repeat them in missing fields.
        if ("music_mode" in model.model_fields and "music_mode" not in candidate
                and mode in {"lyrics", "instrumental"}):
            candidate["music_mode"] = mode
        if ("vocal_gender" in model.model_fields and "vocal_gender" not in candidate
                and candidate.get("music_mode") == mode):
            if mode == "instrumental":
                candidate["vocal_gender"] = None
            elif mode == "lyrics" and direction.get("vocal_type") in {"male", "female"}:
                candidate["vocal_gender"] = direction["vocal_type"]
        locked = {}
        for key, value in list(candidate.items()):
            try:
                locked[key] = canonical_field(model, key, value)
                candidate[key] = locked[key]
            except ValidationError:
                if key in {"lyrics", "lyric_outline", "music_brief"}:
                    return None
                candidate.pop(key)  # Only missing/invalid envelope metadata may be supplied.
        if set(model.model_fields) - {"song_title", "understanding", "music_mode", "vocal_gender"} - set(locked):
            return None
        mode = locked.get("music_mode") or payload.get("input", {}).get("direction", {}).get("music_mode")
        if "lyrics" in locked and ((mode == "lyrics" and locked["lyrics"] is None)
                                   or (mode == "instrumental" and locked["lyrics"] is not None)):
            return None
        if mode == "lyrics" and "lyric_outline" in locked:
            require_text_content(locked["lyric_outline"])
        return {"payload_hash": fingerprint(payload), "source": candidate, "locked": locked}
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError):
        return None


def checked(payload):
    flag = payload.get("context", {}).get(KEY)
    if not isinstance(flag, dict) or set(flag) != {"payload_hash", "source", "locked"}:
        raise ValueError("invalid format repair context")
    if flag["payload_hash"] != fingerprint(payload):
        raise ValueError("stale format repair source")
    model = response_schema("planning_generation", payload)
    if (not isinstance(flag["source"], dict) or flag["source"] != flag["locked"]
            or set(flag["locked"]) - set(model.model_fields)):
        raise ValueError("invalid locked format fields")
    if set(model.model_fields) - {"song_title", "understanding", "music_mode", "vocal_gender"} - set(flag["locked"]):
        raise ValueError("format source lacks creative content")
    for name, value in flag["locked"].items():
        if canonical_field(model, name, value) != value:
            raise ValueError("invalid format source field")
    return flag


def check_result(payload, result):
    flag = checked(payload)
    if set(result) != set(response_schema("planning_generation", payload).model_fields):
        raise ValueError("format repair changed output scope")
    if any(result.get(key) != value for key, value in flag["locked"].items()):
        raise ValueError("format repair changed existing content")
