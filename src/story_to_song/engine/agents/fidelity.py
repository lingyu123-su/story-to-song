"""Require visible coverage and source citations; semantics still need review."""

import re
import unicodedata

from pypinyin import pinyin, Style
from .lyrics import AUTHOR_SLOT, SECTION_LABEL
from story_to_song.engine.creations.languages import LANGUAGE_NAMES

MAX_RESPONSE_QUOTE_CHARS = 600
_LATIN_NAME_CANDIDATE = re.compile(
    r"(?<![A-Za-z])[A-Z][a-z]+(?:[ -][A-Z][a-z]+){1,5}(?![A-Za-z])")


def lyric_observations(draft: dict, *, language: str | None = None) -> dict:
    """Describe the delivered text, without pretending to measure sung rhythm."""
    sections = []
    occurrences = {}
    for raw in (draft.get("lyrics") or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if SECTION_LABEL.fullmatch(line):
            sections.append({"label": line, "line_ids": [], "characters": [], "endings": [], "final_candidates": []})
            continue
        if not sections:
            sections.append({"label": "unlabelled", "line_ids": [], "characters": [], "endings": [], "final_candidates": []})
        letters = "".join(re.findall(r"[\w\u4e00-\u9fff]", line))
        sections[-1]["line_ids"].append(f's{len(sections)}l{len(sections[-1]["characters"]) + 1}')
        sections[-1]["characters"].append(len(letters))
        # Normalize only the observation, never the actual lyrics or quotes.
        word_tail = re.search(r"([^\W\d_]+(?:['’-][^\W\d_]+)*)[^\w]*$",
                              unicodedata.normalize("NFC", line))
        ending = word_tail.group(1) if word_tail and unicodedata.name(word_tail.group(1)[-1], "").startswith(("LATIN ", "CYRILLIC ")) else letters[-4:]
        sections[-1]["endings"].append(ending)
        # All dictionary readings of the final Han character, not a selected
        # pronunciation or a rhyme/metrical verdict. Mixed-language tails stay
        # unknown instead of silently moving back to an earlier Chinese word.
        han_tail = re.fullmatch(r"[\u4e00-\u9fff]", letters[-1:]) if language in {None, 'zh'} else None
        readings = pinyin(han_tail.group(), style=Style.FINALS, heteronym=True,
                          strict=True, v_to_u=True, errors="ignore") if han_tail else []
        sections[-1]["final_candidates"].append(readings[0] if readings else [])
        occurrences[line] = occurrences.get(line, 0) + 1
    return {"sections": sections, "body_lines": sum(len(s["characters"]) for s in sections),
            "repetitions": [{"text": text, "count": count} for text, count in occurrences.items() if count > 1]}


def lyric_layout_issues(draft: dict, target: str) -> list[str]:
    if draft.get("music_mode") != "lyrics" or target == "prompt":
        return []
    body = [line.strip() for line in (draft.get("lyrics") or "").splitlines()
            if line.strip() and not SECTION_LABEL.fullmatch(line.strip())]
    if not body:
        return ["实际歌词没有可演唱正文，不能只交段落标签。按选择的结构输出完整歌词。"]
    return []


def lyric_language_body(draft: dict, lyric_message: str = "", recipient_name: str = "") -> str:
    """Text used for language checks; never rewrite the delivered lyrics."""
    authored_lines = sorted({line.strip() for line in lyric_message.splitlines() if line.strip()},
                            key=len, reverse=True)
    body = []
    for raw in (draft.get("lyrics") or "").splitlines():
        line = raw.strip()
        if not line or SECTION_LABEL.fullmatch(line):
            continue
        # A literal quote may share a line with its speaker or punctuation.
        # Exempt only those words; surrounding language still gets checked.
        for quote in authored_lines:
            line = line.replace(quote, "")
        if recipient_name:
            line = line.replace(recipient_name, "")
        body.append(line)
    return "\n".join(body)


def lyric_language_issues(draft: dict, language: str, lyric_message: str = "",
                          recipient_name: str = "", *, source_text: str = "") -> list[str]:
    """Catch obvious whole-line language drift without policing loanwords."""
    if draft.get("music_mode") != "lyrics" or language not in LANGUAGE_NAMES:
        return []
    # Source-backed name candidates still need semantic review in the full lyrics.
    names = set(_LATIN_NAME_CANDIDATE.findall(source_text))
    mismatch = False
    for line in lyric_language_body(draft, lyric_message, recipient_name).splitlines():
        han = latin = kana = hangul = cyrillic = 0
        for char in line:
            if not char.isalpha():
                continue
            name = unicodedata.name(char, "")
            han += name.startswith(("CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-"))
            latin += name.startswith("LATIN ")
            kana += name.startswith(('HIRAGANA ', 'KATAKANA '))
            hangul += name.startswith('HANGUL ')
            cyrillic += name.startswith('CYRILLIC ')
        target_count = {"zh": han, "ja": kana + han, "ko": hangul, "ru": cyrillic}.get(language, 0)
        if names and target_count >= 2:
            checked_line = _LATIN_NAME_CANDIDATE.sub(
                lambda match: "" if match.group() in names else match.group(), line)
            latin = sum(unicodedata.name(char, "").startswith("LATIN ")
                        for char in checked_line if char.isalpha())
        # Short Han-only lines can be natural names in English lyrics; leave
        # those to the semantic reviewer and block only longer script drift.
        if language in {'en', 'fr'} and (han >= 5 and han > latin or max(kana, hangul, cyrillic) >= 4 and kana + hangul + cyrillic > latin):
            mismatch = True
            break
        if language == "zh" and max(latin, kana, hangul, cyrillic) >= 4 and latin + kana + hangul + cyrillic > han:
            mismatch = True
            break
        if language == 'ru' and max(latin, han, kana, hangul) >= 6 and latin + han + kana + hangul > cyrillic:
            mismatch = True
            break
        if language == 'ko' and max(latin, han, kana, cyrillic) >= 6 and latin + han + kana + cyrillic > hangul:
            mismatch = True
            break
        if language == 'ja' and max(latin, hangul, cyrillic) >= 6 and latin + hangul + cyrillic > kana + han:
            mismatch = True
            break
    return (["歌词中有整行明显偏离所选语言的内容；保留必须逐字出现的作者原句和收礼人姓名，其余歌词须使用所选语言。"]
            if mismatch else [])


def _lyric_message_matches(lyrics: str, message: str):
    """Find unchanged body quotes without matching or crossing section labels."""
    if not message:
        return
    labels, offset = [], 0
    for line in lyrics.splitlines(keepends=True):
        if SECTION_LABEL.fullmatch(line.strip()):
            labels.append((offset, offset + len(line)))
        offset += len(line)
    for match in re.finditer(re.escape(message), lyrics):
        if not any(match.start() < end and match.end() > start for start, end in labels):
            yield match


def lyric_message_presence_issues(draft: dict, message: str) -> list[str]:
    lyrics = draft.get("lyrics") or ""
    if message and (draft.get("music_mode") != "lyrics"
                    or next(_lyric_message_matches(lyrics, message), None) is None):
        return ["当前演唱用的 lyric_message 必须完整、连续出现在歌词正文中；已有语言译文时以该译文为准，不得再次改写或拆分。使用带歌词形式重新规划与生成。"]
    if not message and AUTHOR_SLOT in lyrics:
        return ["作者未提供歌词原话，不得在歌词中保留原话占位符。"]
    return []


def forbids_core_reprise(user_instruction: str) -> bool:
    """Recognize the same narrow author instruction for prompting and validation."""
    # ponytail: exact, targeted no-reprise phrases only; other counts, wording
    # and author-source constraints still require the semantic reviewer.
    instruction = user_instruction.casefold()
    return any(re.fullmatch(
        r"(?:请)?(?:不要|禁止|不得|避免)(?:重复|复唱)(?:这句(?:话)?|原句|原话|核心句)|"
        r"(?:please\s+)?(?:do not|don't|never|avoid)\s+(?:repeat|reprise)\s+"
        r"(?:this (?:line|sentence|phrase)|the core (?:line|sentence|phrase))", clause.strip())
        for clause in re.split(r"[。；;.!?！？\n]", instruction))


def lyric_message_repetition_issues(draft: dict, message: str, language: str,
                                    user_instruction: str = "") -> list[str]:
    """Honor explicit no-reprise requests; repetition quality belongs to review."""
    if draft.get("music_mode") != "lyrics" or not message or language not in LANGUAGE_NAMES:
        return []
    forbidden = forbids_core_reprise(user_instruction)
    observation = lyric_message_observation(draft, message)
    count = observation["occurrences"]
    if forbidden and count > 1:
        starts = "、".join(map(str, observation["start_lines"]))
        return [f"作者明确要求不重复核心原句，但正文完整出现{count}次；"
                f"起始行（含标签和空行，从1计，仅列前8处）：{starts}。"
                "保留一次原样引用，按作者要求修改其他重复处。"]
    return []


def russian_calendar_date_issues(draft: dict, language: str, message: str = "") -> list[str]:
    """Only complete calendar lines with a year; prose and quoted author words stay out."""
    if language != 'ru' or draft.get('music_mode') != 'lyrics':
        return []
    unit = r'один|два|три|четыре|пять|шесть|семь|восемь|девять'
    day = (rf'(?:{unit}|десять|одиннадцать|двенадцать|тринадцать|четырнадцать|пятнадцать|'
           rf'шестнадцать|семнадцать|восемнадцать|девятнадцать|двадцать(?:\s+(?:{unit}))?|тридцать(?:\s+один)?)')
    month = r'января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря'
    tens = r'двадцать|тридцать|сорок|пятьдесят|шестьдесят|семьдесят|восемьдесят|девяносто'
    ordinal = r'первого|второго|третьего|четв[её]ртого|пятого|шестого|седьмого|восьмого|девятого'
    year = (rf'(?:\d{{4}}|(?:(?:тысяча\s+(?:восемьсот|девятьсот)|две\s+тысячи)\s+)?'
            rf'(?:{tens})\s+(?:{ordinal}))')
    pattern = rf'\s*{day}\s+(?:{month})\s+{year}(?:\s+года)?\s*[,.;!?]?\s*'
    issues = []
    for line in lyric_language_body(draft, message).splitlines():
        if re.fullmatch(pattern, line, re.I):
            issues.append(f'俄语整行日期“{line.strip()}”以基数词表示日数；按本句语法改用序数词及正确格，'
                          '保留原日期与作者指定原句，不为修正日期改动其他唱段或音乐。')
    return issues


def lyric_rule_issues(draft: dict, direction: dict, target: str, language: str,
                      user_instruction: str = "") -> list[str]:
    """One deterministic gate; literary quality and prosody remain independent."""
    if target == "prompt":
        return []
    message = direction.get("lyric_message", "")
    issues = [*lyric_layout_issues(draft, target),
              *lyric_message_presence_issues(draft, message),
              *lyric_language_issues(draft, language, message, direction.get("recipient_name", ""),
                                     source_text=direction.get("love_moment", "")),
              *russian_calendar_date_issues(draft, language, message),
              *lyric_message_repetition_issues(draft, message, language, user_instruction)]
    if (draft.get("music_mode") == "lyrics"
            and not any(character.isalnum() for character in lyric_language_body(draft))):
        issues.append("歌词正文缺少可朗读文字；标点、空白或符号不能代替完整歌词。")
    return list(dict.fromkeys(issues))


def lyric_message_observation(draft: dict, message: str) -> dict:
    """Literal body occurrences with original line positions, not a verdict."""
    lyrics = draft.get("lyrics") or ""
    count, starts = 0, []
    for match in _lyric_message_matches(lyrics, message):
        count += 1
        if len(starts) < 8:
            starts.append(len(lyrics[:match.start() + 1].splitlines()))
    return {"required": bool(message), "occurrences": count, "start_lines": starts,
            "positions_truncated": count > len(starts)}


def audit_lines(draft: dict, *, include_understanding: bool = True) -> list[dict]:
    # Audit summary sentences separately; one true quote must not hide an
    # unsupported assertion elsewhere in a long paragraph.
    sentences = (re.findall(r"[^。！？!?\n]+[。！？!?]?", draft.get("understanding", ""))
                 if include_understanding else [])
    rows = [{"id": f"u{index}", "text": text.strip()} for index, text in enumerate(sentences) if text.strip()]
    seen = set()
    for index, text in enumerate((draft.get("lyrics") or "").splitlines()):
        text = text.strip()
        if not text or SECTION_LABEL.fullmatch(text) or text in seen:
            continue
        seen.add(text)
        rows.append({"id": f"l{index}", "text": text})
    return rows


def _answer_sources(questions: list, answers: list) -> list[str]:
    texts = []
    for answer in answers:
        if answer.get("text"):
            texts.append(answer["text"])
        for question in questions:
            if question["id"] == answer["question_id"]:
                texts.extend(option["label"] for option in question["options"] if option["value"] == answer["option"])
    return texts


def personal_response_sources(source: dict) -> list[str]:
    """Original author text eligible for response quotes, without model proposals."""
    texts = [source.get("direction", {}).get("love_moment", ""), source.get("user_instruction", "")]
    for supplement in source.get("supplements", []):
        for answer in supplement.get("answers", []):
            if answer.get("text"):
                texts.append(answer["text"])
            for question in supplement.get("questions", []):
                if question["id"] == answer.get("question_id"):
                    texts.extend(option["label"] for option in question["options"]
                                 if option["value"] == answer.get("option"))
    return texts


def response_quote_choices(source: dict) -> list[str]:
    """Offer bounded literal units without cutting words to fit a budget."""
    core = source.get('original_lyric_message', source.get("direction", {}).get("lyric_message", ""))
    quotes = []
    for text in personal_response_sources(source):
        for line in text.splitlines():
            start = 0
            for boundary in re.finditer(r"(?<=[。！？!?])|(?<=\.)(?=\s|$)", line):
                end = boundary.end()
                # A title or name initial is not the end of the author's thought.
                if re.search(r"\b(?:(?i:Mr|Mrs|Ms|Dr|Prof|Rev|Sr|Jr|St|Mme|Mlle)|[A-Z])\.$", line[:end]):
                    continue
                quotes.append(line[start:end])
                start = end
            quotes.append(line[start:])
    return ["", *dict.fromkeys(quote for quote in quotes
        if len(quote) <= MAX_RESPONSE_QUOTE_CHARS
        and quote.strip().rstrip("。.!！?？；;").strip() not in core)]


def author_sources(source: dict, context: dict) -> list[str]:
    direction = source["direction"]
    texts = [direction.get("love_moment", ""),
             source.get('original_lyric_message', direction.get("lyric_message", "")),
             source.get("user_instruction", "")]
    texts.extend(source.get("direction_labels", {}).values())
    texts.extend(_answer_sources(context.get("questions", []), context.get("answers", [])))
    for supplement in source.get("supplements", []):
        texts.extend(_answer_sources(supplement.get("questions", []), supplement.get("answers", [])))
    # A saved editing candidate may still contain copied model inventions.
    # Prior drafts never prove themselves; new facts need explicit author input.
    return list(dict.fromkeys(text for text in texts if isinstance(text, str) and text))


def source_units(sources: list[str]) -> list[dict]:
    """Stable original slices, not extracted facts or generated summaries."""
    units = []
    for text in sources:
        for sentence in re.findall(r"[^。！？!?\n]+[。！？!?]?|\n", text):
            for start in range(0, len(sentence), 300):
                chunk = sentence[start:start + 300]
                if chunk.strip():
                    units.append({"id": f"a{len(units)}", "text": chunk})
    return units


def resolve_fact_references(result: dict, units: list[dict]) -> dict:
    """Resolve only supplied IDs; never search, fetch or repair model citations."""
    mapping = {unit["id"]: unit["text"] for unit in units}
    checks = []
    for check in result["fact_checks"]:
        refs = check["evidence_refs"]
        if len(refs) != len(set(refs)) or any(ref not in mapping for ref in refs):
            raise ValueError("invalid evidence reference")
        checks.append({**{key: value for key, value in check.items() if key != "evidence_refs"},
                       "evidence": [mapping[ref] for ref in refs]})
    return {**result, "fact_checks": checks}


def _row_issue(check: dict, sources: list[str]) -> str:
    if not check["supported"]:
        return check["reason"] or "该行没有事实依据，请删除或改为已提供内容。"
    if check["kind"] == "fact" and not check["evidence"]:
        return "事实断言缺少作者原文证据。"
    if check["kind"] in {"allusion", "fiction"}:
        if check["id"].startswith("u"):
            return "心意理解只能概括作者素材，不能把典故或虚构故事当作作者经历。"
        if check["kind"] == "allusion" and not check.get("reference", "").strip():
            return "典故缺少可识别的作品或故事名称；不确定出处时删除或改用明确的比喻。"
        if not check["reason"].strip():
            return "须说明歌词如何明确区分艺术故事与用户真实经历，不能用故事补造共同回忆。"
    if any(not any(quote in text for text in sources) for quote in check["evidence"]):
        return "引用的证据不在作者素材中，不能用模型补写的内容证明它自己。"
    return ""


def preserved_content_blocked(result: dict, rows: list[dict], sources: list[str], target: str) -> bool:
    """A scope lock cannot be repaired by another identical scoped attempt."""
    if target == "all":
        return False
    wanted = {row["id"] for row in rows}
    return any(check["id"] in wanted and _row_issue(check, sources)
               and (check["id"].startswith("u") or target == "prompt")
               for check in result["fact_checks"])


def check_factual_review(result: dict, rows: list[dict], sources: list[str]) -> list[str]:
    checks = result["fact_checks"]
    wanted = {row["id"] for row in rows}
    actual = [check["id"] for check in checks]
    if len(actual) != len(set(actual)) or set(actual) != wanted:
        return ["审核未逐行覆盖本轮理解和歌词，须对照原始素材重新审核，不能仅凭总体印象通过。"]
    issues = []
    for check in checks:
        issue = _row_issue(check, sources)
        if issue:
            issues.append(f"{check['id']}：{issue}")
    return issues
