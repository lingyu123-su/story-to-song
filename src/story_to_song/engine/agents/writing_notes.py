"""Render bounded final choices; legacy notes remain readable, never evidence."""

import unicodedata

LABELS = {
    "zh": ("表达重点", "参照歌曲", "未选择有把握的歌曲", "借用方法"),
    "en": ("Expression", "Reference", "No reference selected", "Approach"),
    "fr": ("Intention", "Référence", "Aucune référence retenue", "Procédé"),
    "ru": ("Замысел", "Референс", "Референс не выбран", "Приём"),
    "ja": ("伝えたいこと", "参考曲", "参考曲は未選択", "参考にした手法"),
    "ko": ("전하고 싶은 마음", "참고곡", "선택한 참고곡 없음", "참고한 방식"),
}


def _empty_reference(song):
    if (not isinstance(song, dict) or set(song) != {"title", "creator", "method"}
            or song["creator"] is not None):
        return False
    return all(isinstance(song[key], str) and len(song[key]) <= limit
               and all(char in "\t\r\n" or unicodedata.category(char)[0] in {"P", "Z"} for char in song[key])
               for key, limit in (("title", 100), ("method", 160)))


def render_final_notes(value, language="zh"):
    from .contracts import FinalLyricNotes
    if isinstance(value, dict) and _empty_reference(value.get("reference_song")):
        value = {**value, "reference_song": None}
    notes = FinalLyricNotes.model_validate(value).model_dump()
    expression, reference, unselected, method = LABELS.get(language, LABELS["zh"])
    lines = [f'{expression}：{notes["one_thing"]}']
    song = notes["reference_song"]
    if song is None:
        lines.append(f'{reference}：{unselected}')
    else:
        creator = f'（{song["creator"]}）' if song["creator"] else ""
        lines.extend((f'{reference}：{song["title"]}{creator}', f'{method}：{song["method"]}'))
    return "\n".join(lines)


def normalize_writing_notes(stage, payload, value):
    if (stage != "planning_generation" or payload.get("version", 2) < 5
            or not isinstance(value, dict) or "lyric_outline" not in value):
        return value
    notes = value["lyric_outline"]
    if isinstance(notes, dict):
        language = payload.get("input", {}).get("direction", {}).get("interface_language", "zh")
        return {**value, "lyric_outline": render_final_notes(notes, language)}
    mode = value.get("music_mode", payload.get("input", {}).get("direction", {}).get("music_mode"))
    if notes is None and mode == "instrumental":
        return {**value, "lyric_outline": ""}
    return value
