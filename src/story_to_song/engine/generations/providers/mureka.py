import re

import httpx
from story_to_song.engine.agents.lyrics import SECTION_LABEL
from story_to_song.engine.model_retry import request_with_retry

API_BASE_URL = "https://api.mureka.ai"
MODEL_ID = "mureka-9"
HTTP_TIMEOUT_SECONDS = 45
SONG_GENERATE_PATH = "/v1/song/generate"
INSTRUMENTAL_GENERATE_PATH = "/v1/instrumental/generate"

class MurekaError(Exception):
    def __init__(self, code: str, uncertain: bool = False):
        self.code = code
        self.uncertain = uncertain
        super().__init__(code)


def music_prompt_format_issues(prompt: str) -> list[str]:
    if '\u200b' not in prompt:
        return []
    return ['音乐提示含U+200B零宽空格，可能拆开速度、声别或乐器名称；'
            '用完整词与普通空格重新生成清楚的音乐指令，保留声音方向、歌词与已定演唱参数，'
            '不直接删字符拼接不同单词，也不修改歌词中的原话。']


def contains_lyrics(prompt: str, lyrics: str | None) -> bool:
    """Detect copied lyric lines without mistaking section cues for lyrics."""
    normalize = lambda text: re.sub(r"[\W_]+", "", text, flags=re.UNICODE).casefold()
    text = normalize(prompt)
    lines = [raw for raw in (lyrics or "").splitlines()
             if raw.strip() and not SECTION_LABEL.fullmatch(raw.strip())]
    if any(len(normalize(line)) >= 6 and normalize(line) in text for line in lines):
        return True
    # Short excerpts need an explicit lyric/performance reference; ordinary
    # quotes and unmarked fragments still need quality review.
    quotation = r'''(?:“([^”]+)”|‘([^’]+)’|「([^」]+)」|『([^』]+)』|"([^"]+)"|'([^']*(?:'[A-Za-z][^']*)*)')'''
    references = (
        (r"(?:歌词|唱词|核心句|原句|原话|\blyrics?|\bcore\s+(?:line|phrase|sentence))\s*[:：]?\s*" + quotation, False),
        (r"(?:唱到|唱起|唱出|唱完|\b(?:sing|sings|sung|emphasize|stretch|hold)\s+)\s*" + quotation, True),
        (r"落到\s*" + quotation + r"(?=\s*时)", True),
        (r"(?:句尾|重音(?:落在|放在)|咬字(?:落在|针对))"
         r"(?:\s*[，,]?\s*(?:呼应|对应))?\s*" + quotation, True),
        (r"(?:在|\b(?:at|on)\s+)\s*" + quotation + r"(?=\s*(?:处|这句|这一句|这行|这一行|\b(?:line|phrase|words?)\b))", True),
    )
    def matches_fragment(fragment: str, section_cues: bool) -> bool:
        if not normalize(fragment) or section_cues and SECTION_LABEL.fullmatch(f"[{fragment.strip()}]"):
            return False
        if re.search(r"[A-Za-z]", fragment):
            words = re.findall(r"\w+", fragment)
            pattern = r"(?<![\w’'])" + r"\W+".join(map(re.escape, words)) + r"(?![\w’'])"
            return bool(re.search(pattern, "\n".join(lines), re.IGNORECASE))
        return normalize(fragment) in normalize("\n".join(lines))

    for reference, section_cues in references:
        for match in re.finditer(reference, prompt, re.IGNORECASE):
            if matches_fragment(next(part for part in match.groups() if part is not None), section_cues):
                return True
    # Quoted word groups before a delivery verb are sung text, not timbre labels.
    delivered = (r"(?:把|将)\s*((?:" + quotation + r")(?:\s*[、，,和与及]?\s*(?:" + quotation + r")){0,5})"
                 r"\s*(?:这(?:些|几个|两个)?(?:字|词|句))?\s*(?:唱|咬|重读|拖长|拉长)")
    for match in re.finditer(delivered, prompt):
        if any(matches_fragment(next(part for part in quote.groups() if part is not None), True)
               for quote in re.finditer(quotation, match[1])):
            return True
    for match in re.finditer(r"(?:随|随着|跟随)\s*" + quotation
                             + r"\s*(?:稍微|逐渐|渐渐|缓慢|慢慢|稍)?\s*(?:推远|拉远|淡出|收束|展开)", prompt):
        if matches_fragment(next(part for part in match.groups() if part is not None), True):
            return True
    # Long quoted emphasis can identify a sung passage without saying "lyrics".
    for match in re.finditer(r"(?:突出|强调)\s*" + quotation, prompt):
        fragment = next(part for part in match.groups() if part is not None)
        long_enough = (len(re.findall(r"\w+", fragment)) >= 3 if re.search(r"[A-Za-z]", fragment)
                       else len(normalize(fragment)) >= 6)
        if long_enough and matches_fragment(fragment, True):
            return True
    # Explicit word lists such as “重音落在names、own等核心词” are lyric references too.
    unquoted = (r"(?:重音|咬字|延音|延展|强调)(?:放在|落在|落到|位于|针对)\s*"
                r"([A-Za-z][A-Za-z’' \t,，、/-]{0,120}?)\s*(?:等)?(?:核心词|关键词|词组|这些词|等词)")
    for match in re.finditer(unquoted, prompt, re.IGNORECASE):
        for fragment in re.split(r"[,，、/]|\s+and\s+", match[1], flags=re.IGNORECASE):
            if matches_fragment(fragment.strip(), True):
                return True
    return False


def contains_lyric_instructions(prompt: str) -> bool:
    # ponytail: only explicit preservation/rewrite rules; semantic story rules
    # and arrangement contradictions still require quality review.
    chinese = re.sub(r"\s+", "", prompt)
    return bool(re.search(
        r"(?:核心句|原句|原话|歌词原文)(?:须|必须|务必|应|需|要)?(?:(?:原样|逐字)(?:保留|保持|引用)|一字不改)"
        r"|(?:保留|保持)(?:核心句|原句|原话|歌词原文)(?:原样|不变|原文)"
        r"|(?:不为|不要为|不得为)押韵(?:而)?改写", chinese)
        or re.search(r"\b(?:keep|preserve|retain)\s+(?:the\s+)?"
                     r"(?:core\s+(?:line|phrase|sentence)|original\s+(?:words|lyrics|line))"
                     r"\s+(?:verbatim|unchanged)\b", prompt, flags=re.IGNORECASE))


def _audit_prompt(prompt: str) -> str:
    """Read known English field headings through the existing compiled checks."""
    labels = {"genre": "曲风", "mood": "情绪", "rhythm": "律动", "vocal": "人声",
              "instruments": "乐器", "structure": "结构", "mix": "制作", "production": "制作",
              "limits": "限制", "restrictions": "限制"}
    translated = re.sub(r"(^|[；;\n])\s*(" + "|".join(labels) + r")\s*[:：]\s*",
                        lambda match: match[1] + labels[match[2].casefold()] + "：",
                        prompt, flags=re.I)
    if translated == prompt:
        return prompt
    translated = re.sub(r"结构：Order\s+(.*?)[；;\r\n]\s*",
                        lambda match: "结构：演唱顺序 " + match[1] + "；编排动态 ",
                        translated, count=1, flags=re.I)
    return translated.replace(";", "；").replace(":", "：")


def vocal_direction_issues(prompt: str, music_mode: str, vocal_gender: str | None) -> list[str]:
    if music_mode != "lyrics" or vocal_gender not in ("male", "female"):
        return []
    prompt = _audit_prompt(prompt)
    # Only explicit lead requests/alternatives; complex prose, backing vocals
    # and timbre descriptions still need quality review.
    field = re.search(r"(?:^|[；;\n])人声\s*[:：](.*?)(?=[；;\n](?:曲风|情绪|律动|乐器|结构|制作|限制)\s*[:：]|$)", prompt, re.S)
    for clause in re.split(r"[，,；;。\n]", field[1] if field else prompt):
        clause = re.sub(r"^\s*人声\s*[:：]", "", clause)
        # Adjacent alternative lead voices stay unresolved even with a matching prefix.
        voice = r"(?:男声|女声|\bmale\b|\bfemale\b)"
        for choice in re.finditer("(" + voice + r")(?:\s+(?:lead\s+)?(?:vocals?|voice|singer))?"
                                  r"\s*(?:或者|或是|或|[/／]|\bor\b)\s*(" + voice + ")", clause, re.I):
            before, after = clause[:choice.start()], clause[choice.end():]
            genders = [{"男声": "male", "女声": "female"}.get(value.casefold(), value.casefold())
                       for value in choice.groups()]
            if genders[0] == genders[1]:
                continue
            if (re.search(r"(?:伴唱|和声|backing vocals?|harmonies)\s*[^：:]*$", before, re.I)
                    or re.match(r"\s*(?:伴唱|和声|backing vocals?\b|harmony\b|harmonies\b)", after, re.I)):
                continue
            if (re.search(r"(?:不要|不用|避免|禁止|没有|无|不含|不使用|不需要|像|如同|仿佛|介于|"
                          r"\bno\b|\bwithout\b|\bavoid\b|\blike\b|\bbetween\b|"
                          r"\b(?:do not|don't|never)\s+(?:use|include)\b)\s*[^：:]*$", before, re.I)
                    or re.match(r"\s*(?:般|似的|一样|的音色|[- ]like\b|[- ]sounding\b|"
                                r"(?:都|均)?(?:不要|不用|不使用|不需要)|"
                                r"(?:(?:are|is|should|must)\s+)?not\b)", after, re.I)):
                continue
            expected = "男声" if vocal_gender == "male" else "女声"
            return [f"已确定{expected}演唱，但音乐人声仍留有备选“{choice[0]}”；只保留已定主唱声别，不修改歌词。"]
        cue = re.fullmatch(r"\s*(?:(男声|女声)(?:主唱|独唱|演唱)?|"
                          r"(male|female)\s+(?:lead(?:\s+vocals?)?|solo\s+vocals?|singer|voice|vocals?))\s*", clause, re.I)
        if not cue:
            continue
        selected = {"男声": "male", "女声": "female"}.get(cue[1], (cue[2] or "").lower())
        if selected != vocal_gender:
            expected = "男声" if vocal_gender == "male" else "女声"
            return [f"已确定{expected}演唱，但音乐指示写“{cue[0].strip()}”；统一主唱声别，不修改歌词。"]
    return []


def instrument_choice_issues(prompt: str) -> list[str]:
    # ponytail: adjacent known instrument choices only; unknown names,
    # metaphors and complex alternatives still require the craft reviewer.
    names = ("钢琴", "吉他", "贝斯", "小提琴", "大提琴", "弦乐", "箫", "竹笛", "笛", "长笛",
             "古筝", "二胡", "竖琴", "鼓", "单簧管", "萨克斯", "合成器",
             "acoustic guitar", "bamboo flute", "piano", "guitar", "bass", "violin", "cello",
             "strings", "xiao", "flute", "harp", "drums", "clarinet", "saxophone", "synthesizer")
    instruments = "(?:" + "|".join(
        r"\b" + re.escape(name) + r"\b" if name.isascii() else re.escape(name)
        for name in sorted(names, key=len, reverse=True)) + ")"
    issues = []
    for clause in re.split(r"[，,；;。.!?！？\n]", prompt):
        for choice in re.finditer(instruments + r"\s*(?:或者|或是|或|\bor\b)\s*" + instruments, clause, re.I):
            before, after = clause[:choice.start()], clause[choice.end():]
            if (re.search(r"(?:不要|不用|避免|禁止|没有|无|不含|不使用|不采用|不加入|不需要|"
                          r"\bno\b|\bwithout\b|\bavoid\b|\b(?:do not|don't|never)\s+(?:use|include)\b)\s*[^：:]*$", before, re.I)
                    or re.match(r"\s*(?:(?:都|均)?(?:不要|不用|不使用|不采用|不加入|不需要)|"
                                r"(?:(?:are|is|should|must)\s+)?not\b|[- ]free\b)", after, re.I)):
                continue
            # A sound comparison isn't asking the music model to pick an instrument.
            if (re.match(r"\s*(?:般|似的|一样|的音色|[- ]like\b|[- ]sounding\b)", after, re.I)
                    or re.search(r"(?:像|如同|仿佛|\blike\b)\s*[^：:]*$", before, re.I)):
                continue
            issues.append(f"音乐方向仍有乐器备选“{choice[0]}”；按已选核心乐器明确一种实际安排，"
                          "同步相关曲风与编排，不把选择交给音乐模型，不修改歌词。")
    return list(dict.fromkeys(issues))


_LYRIC_ORDER = (r"(?:^|[；;\r\n])[ \t]*结构\s*[:：]\s*演唱顺序\s+(.*?)"
                r"[；;\r\n]\s*编排动态\s+")


def lyric_performance_order(prompt: str) -> list[str]:
    """Share the compiler's explicit sung order with writing and submission."""
    match = re.search(_LYRIC_ORDER, _audit_prompt(prompt), re.S)
    labels = re.findall(r"\[[^\]\n]+\]", match[1]) if match else []
    return labels if labels and all(SECTION_LABEL.fullmatch(label) for label in labels) else []


def lyric_structure_issues(prompt: str, lyrics: str | None, *, check_timeline: bool = True,
                           check_coverage: bool = False) -> list[str]:
    # ponytail: compare this compiler's explicit order with recognized lyric
    # headings only; free-form directions and unlabelled lyrics need review.
    match = re.search(_LYRIC_ORDER, _audit_prompt(prompt), re.S)
    actual = [line.strip() for line in (lyrics or "").splitlines() if SECTION_LABEL.fullmatch(line.strip())]
    if not match or not actual:
        return []
    expected = lyric_performance_order(prompt)
    if not expected:
        return []

    aliases = {"主歌": "verse", "副歌": "chorus", "预副歌": "prechorus", "桥段": "bridge",
               "尾声": "outro", "前奏": "intro", "间奏": "interlude"}

    def normalize(labels):
        counts, result = {}, []
        for label in labels:
            kind, number = re.fullmatch(r"(.+?)(\d*)", re.sub(r"[\s-]", "", label[1:-1]).casefold()).groups()
            kind = aliases.get(kind, kind)
            number = int(number) if number else counts.get(kind, 0) + 1
            counts[kind] = number
            result.append((kind, number))
        return result

    try:
        sung = normalize(actual)
        mismatch = normalize(expected) != sung
    except ValueError:
        return ["歌词段落编号无效，请修正后再确认。"]
    if mismatch:
        return ["歌词段落顺序与音乐提示不一致，请同步调整音乐方向后再确认。"]
    if not check_timeline:
        return []
    # Only numbered timeline headings, not free prose or note values like “二分音符”.
    timeline = re.split(r"(?:^|[；;\n])\s*制作\s*[:：]", _audit_prompt(prompt)[match.end():], maxsplit=1)[0]
    timeline = re.sub(r"→|⇒|->", "；", timeline)
    section_names = {"verse": "主歌", "chorus": "副歌", "prechorus": "预副歌", "bridge": "桥段", "outro": "尾声"}
    timeline = re.sub(r"(^|[；;。\n\r])\s*(pre[- _]?chorus|verse|chorus|bridge|outro)\s*([1-9])?\s*(?=[:：（(])",
                      lambda cue: cue[1] + section_names[re.sub(r"[- _]", "", cue[2].casefold())] + (cue[3] or ""),
                      timeline, flags=re.I)
    issues = []
    action_start = (r"人声|保留|加入|回到|抽去|撤去|仅|只留|钢琴|木吉他|鼓组|弦乐|"
                    r"同样(?:抬升|展开|汇合|进入|演唱)")
    boundary = r"(?:[:：（(]|(?=" + action_start + r"))"
    headings = re.finditer(r"(?:^|[；;。\n\r])\s*(预副歌|主歌|副歌|桥段)\s*"
                           r"([一二三四五六七八九1-9])\s*" + boundary + r"([^；;。\n\r]*)", timeline)
    # Explicit return destinations also name sung sections; motif references do not.
    destinations = []
    for cue in re.finditer(r"(?:接回|接入|接|返回|回到|进入)\s*(预副歌|主歌|副歌|桥段)\s*"
                           r"([一二三四五六七八九1-9])(?=[：:，,；;。\s]|$)([^；;。\n\r]*)", timeline):
        if re.search(r"(?:不|别|不要|不再|不得|不应|不必|无需|避免|禁止|而非)\s*$", timeline[:cue.start()]):
            continue
        destinations.append(cue)
    for cue in (*headings, *destinations):
        kind, number, body = cue.groups()
        body = body.lstrip(" ：:，,")
        number = int(number) if number.isascii() else "一二三四五六七八九".index(number) + 1
        if re.match(r"\s*(?:纯器乐|无人声|无演唱|仅器乐|仅伴奏|器乐(?:版|再现|复现)|instrumental\b)", body, re.I):
            continue
        if (aliases[kind], number) not in sung:
            issues.append(f"编排动态出现“{kind}{number}”，实际歌词没有对应唱段；按已保留唱段同步音乐，不新增或修改歌词。")
    # Compare only explicit chronological headings with uniquely located sung sections.
    # Unnumbered repeated choruses and prose references remain with quality review.
    previous = None
    for cue in re.finditer(r"(?:^|[；;。\n\r])\s*(预副歌|主歌|副歌|桥段|尾声)"
                           r"([一二三四五六七八九1-9])?\s*" + boundary +
                           r"([^；;。\n\r]*)", timeline):
        kind, number, body = cue.groups()
        if re.match(r"\s*(?:纯器乐|无人声|无演唱|仅器乐|仅伴奏|器乐(?:版|再现|复现)|instrumental\b)", body, re.I):
            continue
        choices = [(index, item) for index, item in enumerate(sung) if item[0] == aliases[kind]]
        if number:
            number = int(number) if number.isascii() else "一二三四五六七八九".index(number) + 1
            choices = [(index, item) for index, item in choices if item[1] == number]
        if len(choices) != 1:
            continue
        position, _ = choices[0]
        label = kind + (str(number) if number else "")
        if previous and position < previous[0]:
            issues.append(f"编排动态先写“{previous[1]}”再写“{label}”，与实际歌词唱段顺序相反；"
                          "按保留歌词重排音乐时间线，不新增或修改歌词。")
        previous = position, label
    if check_coverage:
        verses = {number for kind, number in sung if kind == 'verse'}
        # A partial numbered enumeration is checkable. Shared/free-form verse
        # directions and whether an action is musically sufficient need review.
        pattern = (r"第\s*([一二三四五六七八九1-9])\s*(?:段\s*)?主歌|"
                   r"主歌\s*([一二三四五六七八九1-9])(?![一二三四五六七八九十\d]|分音符|分休止符)|"
                   r"\bverse\s*([1-9])(?!\d)\b")
        mentions = list(re.finditer(pattern, timeline, re.I))
        numbered = set()
        for cue in mentions:
            number = next(value for value in cue.groups() if value is not None)
            numbered.add(int(number) if number.isascii() else '一二三四五六七八九'.index(number) + 1)
        # Shared headings may lead straight into an action, without a colon.
        shared_boundary = (r'(?=[:：（(]|吉他|保持|维持|' + action_start +
                           r'|\b(?:keep|stay|remain|share|use|feature)s?\b)')
        # Shared directions such as Verse 1–2 cover both verses, not just 1.
        ranges = (r'(?:^|[；;。\n\r])\s*(?:主歌|verses?)\s*'
                  r'([一二三四五六七八九1-9])\s*[-–—至到]\s*'
                  r'([一二三四五六七八九1-9])\s*' + shared_boundary)
        for cue in re.finditer(ranges, timeline, re.I):
            start, end = (int(value) if value.isascii() else '一二三四五六七八九'.index(value) + 1
                          for value in cue.groups())
            if start > end:
                continue
            numbered.update(range(start, end + 1))
            for number in range(start, end + 1):
                if number not in verses:
                    issues.append(f'编排主歌区间包含“主歌{number}”，实际歌词没有对应唱段；'
                                  '按已保留唱段同步音乐，不新增或修改歌词。')
        # Shared numbered lists cover their members, not the intervening verses.
        groups = (r'(?:^|[；;。\n\r])\s*(?:主歌|verses?)\s*'
                  r'([一二三四五六七八九1-9](?:\s*(?:[、，,]|和|与|\band\b)\s*'
                  r'[一二三四五六七八九1-9])+)\s*' + shared_boundary)
        for cue in re.finditer(groups, timeline, re.I):
            members = {int(value) if value.isascii() else '一二三四五六七八九'.index(value) + 1
                       for value in re.findall(r'[一二三四五六七八九1-9]', cue[1])}
            numbered.update(members)
            for number in sorted(members - verses):
                issues.append(f'编排主歌分组包含“主歌{number}”，实际歌词没有对应唱段；'
                              '按已保留唱段同步音乐，不新增或修改歌词。')
        unnumbered = re.sub(groups, '', timeline, flags=re.I)
        unnumbered = re.sub(ranges, '', unnumbered, flags=re.I)
        unnumbered = re.sub(pattern, '', unnumbered, flags=re.I)
        if (len(verses) >= 3 and len(verses & numbered) >= 2
                and not re.search(r'主歌|\bverses?\b', unnumbered, re.I)):
            for number in sorted(verses - numbered):
                issues.append(f"编排正文逐段列了其他主歌，但没有实际主歌{number}的安排；"
                              "在保留歌词顺序中补充本段声音动作和转接，不新增或修改歌词。")
    return list(dict.fromkeys(issues))


def arrangement_entry_issues(prompt: str) -> list[str]:
    # ponytail: only explicit Chinese first-entry and "加入<instrument list>"
    # cues in the compiled format; ambiguous wording/exits need quality review.
    match = re.search(r"(?:^|[；;\r\n])[ \t]*乐器\s*[:：]\s*(.*?)"
                      r"[；;\r\n]\s*结构\s*[:：]\s*演唱顺序\s+(.*?)"
                      r"[；;\r\n]\s*编排动态\s+(.*?)"
                      r"(?:[；;\r\n]\s*制作\s*[:：]|$)", _audit_prompt(prompt), re.S)
    if not match:
        return []
    roles, sequence, timeline = match.groups()
    kinds = {"verse": "主歌", "chorus": "副歌", "bridge": "桥段", "outro": "尾声", "intro": "前奏"}
    kinds.update({kind: kind for kind in kinds.values()})
    counts, positions = {}, {}
    for index, label in enumerate(re.findall(r"\[([^\]]+)\]", sequence)):
        section = re.fullmatch(r"(verse|chorus|bridge|outro|intro|主歌|副歌|桥段|尾声|前奏)(?:\s*(\d+))?", label.strip(), re.IGNORECASE)
        if section:
            kind = kinds[section[1].lower()]
            number = int(section[2]) if section[2] else counts.get(kind, 0) + 1
            counts[kind] = number
            positions.setdefault((kind, number), index)

    def position(kind, number, *, earliest=False):
        if number:
            numeral = "一二三四五六七八九".find(number)
            number = numeral + 1 if numeral >= 0 else int(number)
            return positions.get((kind, number))
        choices = [index for (section, _), index in positions.items() if section == kind]
        if earliest and choices:
            return min(choices)
        if len(choices) == 1:
            return choices[0]
        return -1 if kind == "前奏" and not choices else None

    instruments = {}
    for part in re.split(r"[；;\r\n]", roles):
        pair = re.split(r"[:：]", part, maxsplit=1)
        if len(pair) == 2 and pair[0].strip():
            instruments[pair[0].strip()] = pair[1]
    if not instruments:
        return []
    equivalents = {"strings": ("弦乐", "弦乐组"), "light percussion": ("轻打击", "轻打击乐")}
    owners = {}
    for name in instruments:
        aliases = equivalents.get(name.casefold(), ())
        family = {name.casefold(), *aliases}
        if sum(other.casefold() in family for other in instruments) > 1:
            aliases = ()
        for term in (name, *aliases):
            owners.setdefault(term, set()).add(name)
    # An alias shared by separately listed instruments cannot locate an entry.
    resolved = {term: next(iter(candidates)) for term, candidates in owners.items() if len(candidates) == 1}
    names = "(?:" + "|".join(re.escape(name) for name in sorted(resolved, key=len, reverse=True)) + ")"
    issues = []
    for name, role in instruments.items():
        role = re.sub(r"^(?:主乐器|点缀乐器|main|accent)\s*[:：，,]\s*", "", role.strip(), flags=re.I)
        entry = next((found for clause in re.split(r"[，,。]", role)
                      if (found := re.fullmatch(r"\s*(?:从|首次在)?(?:第)?([一二三四五六七八九1-9])?(?:段|遍)?"
                          r"(主歌|副歌|桥段|尾声)([一二三四五六七八九1-9])?(?:开始)?(?:首次)?(?:进入|加入|入场|渐入)\s*", clause))), None)
        expected = position(entry[2], entry[1] or entry[3], earliest=True) if entry and not (entry[1] and entry[3]) else None
        if expected is None:
            continue
        for clause in re.split(r"[；;。，,\r\n]", timeline):
            event = re.match(r"\s*(主歌|副歌|桥段|尾声|前奏)([一二三四五六七八九1-9])?\s*[:：]?\s*加入(" + names +
                             r"(?:\s*(?:与|和|、|及)\s*" + names + r")*)"
                             r"(?:(?:轻垫|轻拍|铺底|长音|短音|拨奏|点缀|渐进|应答|推动)[^不非除]{0,24})?\s*$", clause)
            if not event:
                continue
            actual = position(event[1], event[2])
            added = [resolved[term] for term in re.findall(names, event[3])]
            if name in added and actual is not None and actual < expected:
                issues.append(f"{name}首次进入时间冲突：乐器栏写“{entry[0]}”，编排在更早的"
                              f"“{event[0].strip()}”；统一实际进场时间，不修改歌词。")
                break
    return issues


def _request(api_key: str, timeout: int, method: str, path: str, payload=None) -> dict:
    response = request_with_retry(lambda remaining: httpx.request(method, API_BASE_URL + path,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        timeout=remaining, json=payload), method=method, timeout=timeout)
    if response.status_code >= 500:
        raise MurekaError("provider_unavailable", uncertain=True)
    if response.status_code >= 400:
        raise MurekaError("provider_rejected")
    try:
        payload = response.json()
    except ValueError as exc:
        raise MurekaError("invalid_provider_response", uncertain=True) from exc
    if not isinstance(payload, dict):
        raise MurekaError("invalid_provider_response", uncertain=True)
    return payload


def submit_music(api_key: str, timeout: int, revision: dict) -> dict:
    prompt = revision.get("music_prompt")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 1024:
        raise MurekaError("invalid_provider_request")
    if music_prompt_format_issues(prompt):
        raise MurekaError("invalid_music_prompt_format")
    if vocal_direction_issues(prompt, revision.get("music_mode"), revision.get("vocal_gender")):
        raise MurekaError("conflicting_vocal_direction")
    if contains_lyric_instructions(prompt):
        raise MurekaError("lyric_instructions_in_music_prompt")
    if arrangement_entry_issues(prompt) or instrument_choice_issues(prompt):
        raise MurekaError("conflicting_music_arrangement")
    if revision.get("music_mode") == "instrumental":
        payload = {"model": MODEL_ID, "prompt": prompt, "n": 1}
        return _request(api_key, timeout, "POST", INSTRUMENTAL_GENERATE_PATH, payload)
    lyrics = revision.get("lyrics")
    if revision.get("music_mode") != "lyrics" or not isinstance(lyrics, str) or not lyrics.strip() or len(lyrics) > 5000:
        raise MurekaError("invalid_provider_request")
    if contains_lyrics(prompt, lyrics):
        raise MurekaError("lyrics_in_music_prompt")
    if lyric_structure_issues(prompt, lyrics):
        raise MurekaError("lyric_structure_conflict")
    payload = {"model": MODEL_ID, "lyrics": lyrics, "prompt": prompt, "n": 1}
    vocal = revision.get("vocal_gender")
    if vocal in {"female", "male"}:
        payload["gender"] = vocal
    return _request(api_key, timeout, "POST", SONG_GENERATE_PATH, payload)


def submit_remix(api_key: str, timeout: int, revision: dict, song_id, prompt) -> dict:
    song_id = normalize_task_id(song_id)
    lyrics = revision.get('lyrics')
    if (revision.get('music_mode') != 'lyrics' or not isinstance(lyrics, str) or not lyrics.strip()
            or len(lyrics) > 5000 or not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 1024):
        raise MurekaError('invalid_provider_request')
    if contains_lyrics(prompt, lyrics) or contains_lyric_instructions(prompt):
        raise MurekaError('lyrics_in_music_prompt')
    # Remix has no documented model/gender parameter. Lyrics remain separate.
    return _request(api_key, timeout, 'POST', '/v1/song/remix',
                    {'song_id': song_id, 'lyrics': lyrics, 'prompt': prompt, 'n': 1})


def normalize_task_id(task_id) -> str:
    if isinstance(task_id, bool) or not isinstance(task_id, (str, int)) or not task_id:
        raise MurekaError("invalid_provider_task_id")
    task_id = str(task_id)
    if len(task_id) > 128 or not all(char.isalnum() or char in "-_" for char in task_id):
        raise MurekaError("invalid_provider_task_id")
    return task_id


def query_music(api_key: str, timeout: int, kind: str, task_id: str) -> dict:
    endpoint = "instrumental" if kind == "instrumental" else "song"
    task_id = normalize_task_id(task_id)
    return _request(api_key, timeout, "GET", f"/v1/{endpoint}/query/{task_id}")
