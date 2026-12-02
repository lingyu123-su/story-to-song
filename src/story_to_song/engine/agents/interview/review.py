"""Check literal author evidence without Django, tools or model calls."""
from copy import deepcopy
import re
import unicodedata
from .questions import SOURCE_MODES, source_selection, latest_source_answer

QUOTE_TYPOGRAPHY = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})
QUOTED_TEXT = re.compile(r"""(?<!\w)(['"])([^'"\r\n]*?)\1(?!\w)""")
CJK_QUOTED_TEXT = re.compile(r"「([^「」『』\r\n]*)」|『([^「」『』\r\n]*)』")
# Citation counts, not factual-particular counts: the material stage still requires two connected particulars.
EVIDENCE_MINIMUMS = {"emotion": 1, "moments": 1, "details": 1, "music_expectations": 1}


def evidence_gaps(review):
    return {field: {"found": len(review[field]), "needed": count}
            for field, count in EVIDENCE_MINIMUMS.items() if len(review[field]) < count}


def apply_material_verdict(review, answers, state, *, emotion_confirmed=None):
    """A specificity decision cannot bypass literal evidence or source selection."""
    value = deepcopy(review)
    value["material_state"] = state
    if emotion_confirmed is not None:
        value["emotion_confirmed"] = emotion_confirmed
        if not emotion_confirmed:
            value["emotion"] = []
    if state == "specific":
        if value["next_focus"] != "source_choice":
            value.update(sufficient=True, next_focus="complete", next_direction="")
        return review_evidence(value, answers)
    value.update(sufficient=False, next_focus="moments" if state == "missing" else "details",
                 next_direction="沿着已有素材补问一处具体内容，不要求重新讲故事。")
    return value


def quote_typography(text):
    text = text.translate(QUOTE_TYPOGRAPHY)
    def word_quote(match):
        content = next(value for value in match.groups() if value is not None)
        if any(char.isalpha() for char in content) and not any(char in content for char in "\"'‘’“”"):
            return '"' + content + '"'
        return match[0]
    text = CJK_QUOTED_TEXT.sub(word_quote, text)
    # Simple paired text quotes: nested marks, apostrophes and units stay distinct.
    return QUOTED_TEXT.sub(lambda match: '"' + match[2] + '"' if any(c.isalpha() for c in match[2]) else match[0], text)


def quote_position(source, quote):
    position = source.find(quote)
    if position >= 0 or not quote or not quote[0].isupper() or not any(c.isspace() for c in quote):
        return position
    # A fragment may be capitalized when copied; keep every other letter unchanged.
    first = quote[0].lower()
    if len(first) != 1:
        return -1
    fragment = first + quote[1:]
    position = source.find(fragment)
    while position >= 0:
        if position == 0 or not (source[position-1].isalnum() or source[position-1] == "_"):
            return position
        position = source.find(fragment, position+1)
    return -1


def compact_cjk_layout(text):
    def cjk(char):
        return "\u3040" <= char <= "\u30ff" or "\u3400" <= char <= "\u9fff" or "\uf900" <= char <= "\ufaff"

    punctuation = "，。；：！？、‘’“”「」『』（）"
    units = re.compile(r"\s+|\S")
    pieces, spans = [], []
    for match in re.finditer(r"[\s\u200b]+|\S", text):
        value = match[0]
        left = text[match.start()-1] if match.start() else ""
        right = text[match.end()] if match.end() < len(text) else ""
        if (left and right and any(char in value for char in "\r\n\u200b")
                and (cjk(left) and cjk(right) or left in punctuation or right in punctuation)):
            continue
        for unit in units.finditer(text, match.start(), match.end()):
            pieces.append(" " if unit[0].isspace() else unit[0])
            spans.append(unit)
    return "".join(pieces), spans


def literal_quote(quote, row):
    if not quote.strip():
        return None
    for key in ("option", "text"):
        source = row.get(key, "")
        if quote in source:
            return quote
        # One-character typography only; return the actual contiguous source span.
        position = quote_position(quote_typography(source), quote_typography(quote))
        if position >= 0:
            return source[position:position+len(quote)]
        # A copied quote may fold line breaks; preserve word boundaries and restore the source span.
        spans = list(re.finditer(r"\s+|\S", source))
        folded = quote_typography("".join(" " if match[0].isspace() else match[0] for match in spans))
        candidate = quote_typography(re.sub(r"\s+", " ", quote))
        position = quote_position(folded, candidate)
        if position >= 0 and candidate:
            return source[spans[position].start():spans[position+len(candidate)-1].end()]
        # Chinese/Japanese line layout may be omitted when copied; restore its source span.
        compact, spans = compact_cjk_layout(source)
        candidate, _ = compact_cjk_layout(quote)
        position = quote_position(quote_typography(compact), quote_typography(candidate))
        if position >= 0 and candidate:
            return source[spans[position].start():spans[position+len(candidate)-1].end()]
    # Models sometimes add outer whitespace while copying an otherwise exact quote.
    trimmed = quote.strip()
    return literal_quote(trimmed, row) if trimmed and trimmed != quote else None


def evidence_signature(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split()).rstrip(" .。!！?？;；:：")


def scene_source(row):
    return {"text": row.get("text", ""),
            "option": row.get("option", "") if row.get("_option_kind") == "experience" else ""}


def _unique_span(quote, source):
    spans = []
    for field, text in source.items():
        start = text.find(quote)
        if start >= 0:
            if text.find(quote, start + 1) >= 0:
                return None
            spans.append((field, start, start + len(quote)))
    return spans[0] if len(spans) == 1 else None


def _scene_kind(item, review, row):
    kind = item.get("source_kind", "unspecified")
    bindings = [entry for entry in review.get("source_bindings", [])
                if entry["answer_id"] == item["answer_id"]]
    if not bindings:
        return kind
    source = scene_source(row)
    quote = literal_quote(item["quote"], source)
    span = _unique_span(quote, source) if quote else None
    if span is None:
        return None
    kinds = set()
    for entry in bindings:
        original = literal_quote(entry["quote"], source)
        anchor = _unique_span(original, source) if original else None
        if anchor and anchor[0] == span[0] and max(anchor[1], span[1]) < min(anchor[2], span[2]):
            kinds.add(entry["source_kind"])
    # shortcut: only previously identified spans bind a kind; unclassified passages still need semantic review.
    if len(kinds) > 1:
        return None
    return next(iter(kinds)) if kinds else kind


def has_scene_kind(review, kind, answers, *, fields=("moments", "details")):
    sources = {row["id"]: row for row in answers}
    return any(_scene_kind(item, review, sources.get(item["answer_id"], {})) == kind
               and literal_quote(item["quote"], scene_source(sources.get(item["answer_id"], {})))
               for field in fields for item in review.get(field, []))


def _has_reference_source(review, answers):
    sources = {row["id"]: row for row in answers}
    return has_scene_kind(review, "reference", answers) or any(
        item["source_kind"] == "reference" and literal_quote(
            item["quote"], scene_source(sources.get(item["answer_id"], {})))
        for item in review.get("source_bindings", []))


def review_selection(review, answers):
    choice = source_selection(answers)
    if choice:
        return choice
    row = latest_source_answer(answers)
    mode = review.get("source_mode")
    if row and row.get("text", "").strip() and mode in SOURCE_MODES:
        return SOURCE_MODES.index(mode), row["id"]
    return None


def scene_allowed(item, selection, has_reference):
    if selection is None:
        return True
    kind = item.get("source_kind", "unspecified")
    if selection[0] == 1:
        return kind == "author"
    if selection[0] == 0 and has_reference:
        return kind != "author"
    return True


def scene_material(review, answers):
    sources = {row["id"]: row for row in answers}
    selection = review_selection(review, answers)
    has_reference = _has_reference_source(review, answers)
    material = {}
    for field in ("moments", "details"):
        items, seen = [], set()
        for item in review.get(field, []):
            kind = _scene_kind(item, review, sources.get(item["answer_id"], {}))
            if kind is None or not scene_allowed({**item, "source_kind": kind}, selection, has_reference):
                continue
            quote = literal_quote(item["quote"], scene_source(sources.get(item["answer_id"], {})))
            signature = (item["answer_id"], quote, kind)
            if quote and any(c.isalnum() for c in quote) and signature not in seen:
                items.append({"answer_id": item["answer_id"], "quote": quote, "source_kind": kind})
                seen.add(signature)
        material[field] = items
    return material


def music_source(row):
    if ("_source_choice" in row or row.get("_option_kind") == "experience"
            or row.get("_option_kind") == "preference" and row.get("_preference_focus") == "emotion"):
        return {**row, "option": ""}
    return row


def only_inferred_emotion(value, answers):
    sources = {row["id"]: row for row in answers}
    items = value.get("emotion", [])
    return bool(items) and all(item.get("basis") == "inferred" and
        literal_quote(item["quote"], sources.get(item["answer_id"], {})) is not None for item in items)


def only_nonmusic_choices(value, answers):
    sources = {row["id"]: row for row in answers}
    items = value.get("music_expectations", [])
    return bool(items) and all(
        literal_quote(item["quote"], sources.get(item["answer_id"], {})) is not None
        and literal_quote(item["quote"], music_source(sources.get(item["answer_id"], {}))) is None
        for item in items)


def author_material(review, answers):
    """Display source words, never the reviewer's interpretation of them."""
    sources = {row["id"]: row for row in answers}
    scenes = scene_material(review, answers)
    material = {}
    for field in ("emotion", "moments", "details", "music_expectations"):
        if field in scenes:
            material[field] = list(dict.fromkeys(item["quote"] for item in scenes[field]))
            continue
        quotes = []
        for item in review.get(field, []):
            if field == "emotion" and item.get("basis") == "inferred":
                continue
            row = sources.get(item["answer_id"], {})
            if field == "music_expectations":
                row = music_source(row)
            quote = literal_quote(item["quote"], row)
            if quote and any(c.isalnum() for c in quote) and quote not in quotes:
                quotes.append(quote)
        material[field] = quotes
    return material


def review_evidence(value, answers):
    inferred_emotion = only_inferred_emotion(value, answers)
    sources = {row["id"]: row for row in answers}
    selection = review_selection(value, answers)
    required = EVIDENCE_MINIMUMS
    for field in required:
        valid, seen = [], set()
        for item in value[field]:
            if field == "emotion" and item.get("basis") == "inferred":
                continue
            row = sources.get(item["answer_id"], {})
            quote = item["quote"]
            # Only typed experience choices count as confirmed events; old topics do not.
            source = scene_source(row) if field in ("moments", "details") else row
            if field == "music_expectations":
                source = music_source(row)
            original_quote = literal_quote(quote, source)
            if (original_quote is None and field in ("moments", "details") and len(quote) >= 24
                    and selection is None and not value.get("source_bindings")):
                # Fix only an unambiguous source-id typo, never rewrite or complete a quote.
                matches = [candidate for candidate in answers
                           if quote in scene_source(candidate).get("text", "")]
                if len(matches) == 1:
                    row = matches[0]
                    item["answer_id"] = row["id"]
                    original_quote = quote
            if field in ("moments", "details") and value.get("source_bindings"):
                kind = _scene_kind(item, value, row)
                if kind is None:
                    continue
                item["source_kind"] = kind
            text_signature = evidence_signature(item["text"])
            signature = ((item.get("source_kind", "unspecified"), text_signature)
                         if field in ("moments", "details") else text_signature)
            if (any(c.isalnum() for c in quote) and
                    any(c.isalnum() for c in text_signature) and
                    original_quote is not None and signature not in seen):
                item["quote"] = original_quote
                valid.append(item); seen.add(signature)
        value[field] = valid
    has_reference = _has_reference_source(value, answers)
    mixed_sources = has_reference and has_scene_kind(value, "author", answers)
    for field in ("moments", "details"):
        value[field] = [item for item in value[field] if scene_allowed(item, selection, has_reference)]
    missing = next((key for key, count in required.items() if len(value[key]) < count), None)
    model_sufficient = value["sufficient"]
    value["sufficient"] = model_sufficient and missing is None
    if selection and value["next_focus"] == "source_choice":
        value.update(sufficient=missing is None, next_focus="complete", next_direction="")
    # Keep the reviewer's qualitative focus even when another field is still empty.
    if not value["sufficient"] and (value["next_focus"] == "complete" or model_sufficient and missing):
        focus = missing or "moments"
        value["next_focus"] = focus
        value["next_direction"] = {
            "emotion": "连接作者已说的小事，具体问它为什么值得珍惜、最想传达什么。",
            "moments": "沿着作者已说的关系线索，具体问一次实际发生、值得留下的小事。",
            "details": "围绕已确认的小事，具体问一个记得的动作、原话、互动或当时反应。",
            "music_expectations": "了解希望怎样听到这份心意，也允许明确交由系统决定音乐。",
        }[focus]
    if (inferred_emotion and not value["emotion"] and value["moments"] and value["details"]
            and value["next_focus"] in {"complete", "music_expectations", "emotion"}):
        value.update(sufficient=False, next_focus="emotion", next_direction="连接已有小事，询问作者本人想留下或传达的心意，不把推测当已确认感情。")
    if selection and selection[0] == 2 and not has_scene_kind(value, "author", answers, fields=("moments",)):
        value.update(sufficient=False, next_focus="moments", next_direction="请讲一件希望和已有场景结合的、自己的小事。")
    if selection is None and mixed_sources:
        # Confirm once before combining reference and personal scenes.
        value.update(source_mode=None, sufficient=False, next_focus="source_choice", next_direction="")
    return value

