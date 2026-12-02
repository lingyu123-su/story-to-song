"""Compile a Mureka brief into seven ordered, creator-private musical directions."""

import re
import unicodedata
from story_to_song.engine.creations.languages import LANGUAGE_NAMES, ENGLISH_NAMES

from .contracts import CompiledMusicBrief
from .fidelity import lyric_observations
from story_to_song.engine.generations.providers.mureka import (
    arrangement_entry_issues, contains_lyrics, contains_lyric_instructions, music_prompt_format_issues,
    instrument_choice_issues, vocal_direction_issues, lyric_structure_issues,
)

MAX_MUSIC_PROMPT_CHARS = 1024
MAX_INTERNAL_MUSIC_PROMPT_CHARS = 4096
MAX_MUSIC_BRIEF_CHARS = 700
TARGET_MUSIC_BRIEF_CHARS = 600
MUSIC_BRIEF_FIELD_TARGETS = {
    "genre": 30, "emotion": 35, "rhythm": 25, "vocal": 45,
    "instruments": 180, "structure": 180, "production": 35, "restrictions": 25,
}

FIELDS = (("genre", "曲风"), ("emotion", "情绪"), ("rhythm", "律动"), ("vocal", "人声"),
          ("instruments", "乐器"), ("structure", "结构"), ("production", "制作"))

def music_prompt_observation(draft: dict, previous: dict | None = None) -> dict:
    """Measure delivered strings; equality is not an assessment of a revision."""
    current = draft["music_prompt"]
    old = (previous or {}).get("music_prompt")
    return {
        "current_chars": len(current),
        "max_chars": MAX_MUSIC_PROMPT_CHARS,
        "over_limit": len(current) > MAX_MUSIC_PROMPT_CHARS,
        "previous_chars": len(old) if isinstance(old, str) else None,
        "exact_equal_to_previous": current == old if isinstance(old, str) else None,
    }

def music_brief_issues(brief: dict, *, enforce_budget: bool = True,
                      check_fragment_ends: bool = False) -> list[str]:
    """Check complete musical directions and the suggested brief budget."""
    issues = []
    for field, label in FIELDS:
        value = brief.get(field, "")
        if "..." in value or "…" in value:
            issues.append(f"音乐{label}包含省略号占位，须写完整可执行方向，不得省略后续安排。")
    if any("..." in value or "…" in value for value in brief.get("restrictions", [])):
        issues.append("音乐限制包含省略号占位，须完整说明或移除不必要的限制。")
    if check_fragment_ends:
        # A tiny English-tail check, not a grammar checker or lyric constraint.
        for field, label in (*FIELDS, ("restrictions", "限制")):
            values = brief.get(field, []) if field == "restrictions" else [brief.get(field, "")]
            for value in values:
                for phrase in re.split(r"[;；]", value):
                    match = re.search(r"\b(the|and)\s*[,.;:!?]*\s*$", phrase, re.IGNORECASE)
                    if match:
                        issues.append(f"音乐{label}存在以“{match[1].lower()}”结尾的未完成英文短语；"
                                      "补全意思或改写为简短完整的制作说明，不截取旧句前缀。")
    brief_chars = sum(len(str(brief.get(field, ""))) for field, _ in FIELDS)
    brief_chars += sum(len(item) for item in brief.get("restrictions", []))
    if enforce_budget and brief_chars > MAX_MUSIC_BRIEF_CHARS:
        lengths = {field: len(str(brief.get(field, ""))) for field, _ in FIELDS}
        lengths["restrictions"] = sum(len(item) for item in brief.get("restrictions", []))
        over = [f"{field}{lengths[field]}/{target}" for field, target in MUSIC_BRIEF_FIELD_TARGETS.items()
                if lengths[field] > target]
        issues.append(f"七项音乐方向与限制共{brief_chars}字符，超过{MAX_MUSIC_BRIEF_CHARS}字符建议预算；尽量精简到约{TARGET_MUSIC_BRIEF_CHARS}字符，只保留核心指令及实际段落变化。"
                      f"优先压缩超目标栏（当前/参考字符：{'、'.join(over) or '、'.join(f'{k}{v}' for k, v in lengths.items())}），"
                      "改用简短、意思完整的音乐指示短语，不写解释性从句；合并重复意思，不截字或截句。")
    return list(dict.fromkeys(issues))


def _requested_music_language(instruction: str) -> str | None:
    """Recognize independent commands only; ambiguity remains with the reviewer."""
    if re.search(r"\b(?:except|unless)\b|\b(?:don't|do not|never)\s+(?:write|keep|make|use).{0,80}\b(?:English|Chinese|Mandarin)\b|(?:保留|允许).{0,24}(?:中文|汉字)", instruction, re.I):
        return None
    languages = set()
    for sentence in re.split(r"[.!?。！？\n\r]+", instruction):
        sentence = sentence.strip()
        english = re.fullmatch(
            r"(?:for this (?:control|song|track),?\s+)?(?:please\s+)?"
            r"(?:write|keep|make)\s+(?:the\s+)?(?:music (?:brief|prompt)|production instructions)"
            r"\s+(?:entirely\s+|only\s+)?in\s+(English|Chinese|Mandarin)", sentence, re.I)
        chinese = re.fullmatch(
            r"(?:请)?(?:把|将)?(?:音乐简报|音乐提示词|音乐制作说明)(?:全部|全都)?"
            r"(?:用|使用|改为|写成|写为)(英文|英语|中文|汉语)(?:写|撰写|编写|生成)?", sentence) or re.fullmatch(
            r"(?:请)?(?:用|使用)(英文|英语|中文|汉语)(?:写|撰写|编写|生成)"
            r"(?:音乐简报|音乐提示词|音乐制作说明)", sentence)
        if english or chinese:
            language = (english or chinese)[1].casefold()
            languages.add("en" if language in {"english", "英文", "英语"} else "zh")
    return languages.pop() if len(languages) == 1 else None


def music_description_language_issues(draft: dict, brief: dict, instruction: str,
                                     language: str | None) -> list[str]:
    """Catch wholly Han descriptions for explicit English requests, not all language errors."""
    if _requested_music_language(instruction) != "en":
        return []
    order = (" → ".join(section["label"] for section in lyric_observations(draft)["sections"])
             if draft["music_mode"] == "lyrics" else "")
    try:
        values = CompiledMusicBrief.model_validate(brief).model_dump()
        expected = compile_music_prompt(values, music_mode=draft["music_mode"],
            vocal_gender=draft["vocal_gender"], language=language,
            lyric_structure=order, max_length=MAX_INTERNAL_MUSIC_PROMPT_CHARS)
        if expected != draft.get("music_prompt"):
            expected = compile_music_prompt(values, music_mode=draft["music_mode"],
                vocal_gender=draft["vocal_gender"], language=language, prompt_language="en",
                lyric_structure=order, max_length=MAX_INTERNAL_MUSIC_PROMPT_CHARS)
    except (ValueError, TypeError, KeyError):
        return []
    if expected != draft.get("music_prompt"):
        # A stored plan cannot describe an independently edited prompt.
        return []
    fields = {field: [values[field].strip().rstrip("。；;，,")] for field, _ in FIELDS}
    header = f"演唱顺序 {order}；编排动态 "
    if order:
        while fields["structure"][0].startswith(header):
            fields["structure"][0] = fields["structure"][0].removeprefix(header)
    fields["instruments"] = [part.split("：", 1)[1] for part in values["instruments"].split("；") if "：" in part]
    fields["restrictions"] = values["restrictions"]
    if draft["music_mode"] == "instrumental":
        fields.pop("vocal")
    else:
        fields["vocal"] = [re.sub(r"男声|女声|(?:中文|英文|英语|普通话)(?:歌词|演唱)", "", fields["vocal"][0])]
    fields["rhythm"] = [re.sub(r"(?<![A-Za-z])BPM\b", "", fields["rhythm"][0], flags=re.I)]
    issues = []
    for field, texts in fields.items():
        for text in texts:
            names = [unicodedata.name(char, "") for char in text]
            if (any(name.startswith(("CJK UNIFIED IDEOGRAPH", "CJK COMPATIBILITY IDEOGRAPH")) for name in names)
                    and not any(name.startswith("LATIN ") for name in names)):
                issues.append(f"作者明确要求英文音乐制作描述，但{field}栏的描述有汉字、没有拉丁字母；用英文重写该栏，"
                              "保留声音方向和歌词，不翻译程序字段标签。")
                break
    return issues


_JAPANESE_MAIN_LABEL = r"主楽器(?=$|[\s：:;；,.。、!！-])"
_JAPANESE_ACCENT_LABEL = r"(?:装飾楽器|アクセント楽器)(?=$|[\s：:;；,.。、!！-])"


def instrument_layering_issues(instruments: list | None) -> list[str]:
    """Check only explicit role labels; musical function stays with the reviewer."""
    if not instruments or not 4 <= len(instruments) <= 9:
        return []
    categories = []
    for item in instruments:
        role = unicodedata.normalize('NFKC', item.get('role', ''))
        if re.match(r"^\s*(?:主乐器\s*(?:兼|及|和|/|与|、)\s*点缀|"
                    r"点缀(?:乐器)?\s*(?:兼|及|和|/|与|、)\s*主乐器|main\s*[/&]\s*accent)",
                    role, re.I):
            return []
        match = re.match(rf"^\s*(主乐器|点缀(?:乐器)?|{_JAPANESE_MAIN_LABEL}|{_JAPANESE_ACCENT_LABEL}|"
                         r"main(?:\s+instrument)?\b|accent(?:\s+instrument)?\b)", role, re.I)
        if not match:
            return []
        categories.append(match[1].casefold().startswith(('主乐器', '主楽器', 'main')))
    main = sum(categories)
    accent = len(categories) - main
    # This catches clear imbalance, not every deviation from the approximate 1:2 goal.
    if not main or accent <= main or accent > 4 * main:
        return [f"乐器明确标注为{main}种主乐器、{accent}种点缀，层级比例明显失衡；"
                "按约1:2重新分配实际声音职责，不只换标签，不增加同乐器变名凑数；保留歌词与已定演唱参数。"]
    return []


def instrument_role_issues(instruments: list | None) -> list[str]:
    """Reject a category-only role, not a terse musical instruction."""
    missing = [item['name'] for item in instruments or [] if re.fullmatch(
        rf"\s*(?:主乐器|点缀(?:乐器)?|{_JAPANESE_MAIN_LABEL}|{_JAPANESE_ACCENT_LABEL}|"
        r"(?:main|accent)(?:\s+instrument)?)\s*[：:;；,.。、!！-]*\s*",
        unicodedata.normalize('NFKC', item.get('role', '')), re.I)]
    if not missing:
        return []
    return [f"乐器职责只有主乐器／点缀层级标签（{'、'.join(missing)}），没有具体声音功能；"
            "为这些乐器补充实际奏法、动机、律动、和声或应答职责，保持现有声音方向及实际唱段；"
            "仅修音乐简报，不改歌词、歌名、核心句与已定演唱参数。"]


def instrument_name_issues(instruments: list | None) -> list[str]:
    """A structured entry must commit to one instrument before delivery."""
    unresolved = []
    vocal_parts = []
    for item in instruments or []:
        name = unicodedata.normalize('NFKC', item['name'])
        if re.fullmatch(r"人声(?:和声)?|和声|主唱|伴唱|合唱|(?:lead\s+|backing\s+)?vocals?|choir",
                        name.strip(), re.I):
            vocal_parts.append(item['name'])
        outside = name
        # Drum-kit components in parentheses are still one named instrument.
        while re.search(r"\([^()]*\)", outside):
            outside = re.sub(r"\([^()]*\)", "", outside)
        outside = re.sub(r"\b(?:rhythm\s+(?:and|&)\s+blues|rock\s+(?:and|&)\s+roll)\b", "", outside, flags=re.I)
        parts = re.split(r"与|\band\b|(?<=\s)[&+](?=\s)", outside, flags=re.I)
        # Named kit components and their brush technique remain one kit entry.
        drum_parts = len(parts) > 1 and all(re.fullmatch(
            r"(?:刷奏)?(?:底鼓|军鼓|踩镲|吊镲|叮叮镲|嗵鼓)|"
            r"(?:brushed\s+)?(?:(?:kick|snare)(?:\s+drum)?|bass\s+drum|hi[- ]?hats?|"
            r"(?:(?:ride|crash)\s+)?cymbals?|(?:(?:floor|rack)\s+)?tom(?:[- ]tom)?s?)",
            part.strip(), re.I) for part in parts)
        if (re.search(r"[/|、或]|\b(?:or|ou|или)\b|または|もしくは|又は|또는|혹은", name, re.I)
                or (re.search(r"与|\s[&+]\s|\band\b", outside, re.I) and not drum_parts)):
            unresolved.append(item['name'])
    issues = []
    if unresolved:
        issues.append(f"乐器条目仍含候选或组合（{'、'.join(unresolved)}）；每项确定一种乐器，"
                      "同一乐器的奏法或鼓组部件不拆分，实际不同乐器才分成独立条目；保持4–9种及分工，不代选或删词交付，"
                      "只重新生成音乐简报，保留歌词、歌名、核心句与已定演唱参数。")
    if vocal_parts:
        issues.append(f"乐器条目（{'、'.join(vocal_parts)}）不是实际乐器名，而是人声或声部安排；"
                      "按本曲保留必要的主唱、伴唱或合唱要求到vocal栏，纯音乐仍遵从无歌唱要求；"
                      "instruments只列实际乐器及功能，合成器模拟此类音色时明确命名实际乐器。"
                      "不默认删去人声安排凑数，不改歌词、歌名和已定演唱参数。")
    return issues



def relocate_backing_voices(brief: dict) -> dict:
    """Relocate clear backing parts; never invent a replacement instrument."""
    backing = [item for item in brief['instruments'] if re.fullmatch(
        r'和声|人声和声|伴唱|backing\s+vocals?',
        unicodedata.normalize('NFKC', item['name']).strip(), re.I)]
    remaining = [item for item in brief['instruments'] if item not in backing]
    if (not backing or not 4 <= len(remaining) <= 9 or instrument_name_issues(remaining)
            or instrument_role_issues(remaining) or instrument_layering_issues(remaining)):
        return brief
    vocal = brief['vocal']
    for item in backing:
        role = item['role']
        normalized_role = unicodedata.normalize('NFKC', role)
        if (instrument_role_issues([item])
                or re.search(r'主唱|独唱|主乐器|\b(?:lead|solo|main)\b', normalized_role, re.I)
                or not re.search(r'人声|男声|女声|伴唱|和声|合唱|哼唱|'
                                 r'\b(?:vocals?|harmon(?:y|ies)|humming|singing)\b', normalized_role, re.I)):
            return brief
        role = re.sub(r'^\s*(?:点缀(?:乐器)?|accent(?:\s+instrument)?)\s*[:：,，]\s*', '', role, flags=re.I)
        if not any(character.isalnum() for character in role):
            return brief
        instruction = f"{item['name']}：{role}"
        if instruction not in vocal:
            vocal += '；' + instruction
    if len(vocal) > 240:
        return brief
    return {**brief, 'vocal': vocal, 'instruments': remaining}


def music_placeholder_issues(brief: dict, instruments: list | None = None) -> list[str]:
    """Recognize whole placeholder values, not words within real directions or lyrics."""
    rows = [(label, [brief.get(field, "")]) for field, label in FIELDS if field != "instruments"]
    values = ([item.get(key, "") for item in instruments for key in ("name", "role")]
              if instruments is not None else re.split(r"[：:；;]", brief.get("instruments", "")))
    rows.extend((("乐器", values), ("限制", brief.get("restrictions", []))))
    missing = [label for label, values in rows if any(re.fullmatch(
        r"placeholder[0-9]*", unicodedata.normalize("NFKC", value).strip().rstrip("。；;,."), re.I)
        for value in values)]
    if not missing:
        return []
    return [f"音乐{'、'.join(missing)}仍含placeholder占位值，没有实际声音指令；"
            "根据本曲填写完整制作短语与乐器职责，不把占位符交给音乐模型，不截取或手工补成作品。"]


def unresolved_music_fields(brief: dict) -> list[str]:
    """Exact unresolved markers, not style names or automatic performance effects."""
    return [label for field, label in FIELDS if isinstance(brief.get(field), str)
            and re.fullmatch(r"\s*(?:auto|automatic|自动(?:决定|选择)?)\s*[。.!！]?\s*",
                             brief[field], re.I)]


def music_rule_issues(draft: dict, brief: dict, *, user_instruction: str = "",
                      language: str | None = None, instruments: list | None = None) -> list[str]:
    """Shared v5 music gate; callers retain version and revision scope."""
    prompt = draft.get("music_prompt", "")
    issues = music_brief_issues(brief, enforce_budget=False, check_fragment_ends=True)
    issues.extend(music_placeholder_issues(brief, instruments))
    unresolved = unresolved_music_fields(brief)
    if unresolved:
        issues.append(f"音乐{'、'.join(unresolved)}仍是自动选择占位，尚无实际制作方向；"
                      "根据作者心意确定具体声音指令，不把auto转交音乐模型，不修改已确认歌词。")
    issues.extend(music_prompt_format_issues(prompt))
    issues.extend(instrument_name_issues(instruments))
    issues.extend(instrument_role_issues(instruments))
    issues.extend(instrument_layering_issues(instruments))
    # An order-only field is structural incompleteness, not a musical taste verdict.
    structure = brief.get("structure", "")
    labels = re.compile(r"pre[- _]?chorus|spoken[- _]?word|interlude|chorus|verse|bridge|intro|outro|"
                        r"预副歌|前奏|主歌|副歌|桥段?|间奏|尾奏|尾声", re.I)
    if len(labels.findall(structure)) >= 2:
        remainder = labels.sub("", structure)
        if not re.sub(r"[\W\d_一二三四五六七八九十]+", "", remainder, flags=re.UNICODE):
            issues.append("音乐结构只有段落顺序，没有编排动作；按实际唱段补充声部进退、律动或织体变化和转接，"
                          "演唱顺序由程序提供，不修改歌词。")
    issues.extend(arrangement_entry_issues(prompt))
    issues.extend(lyric_structure_issues(prompt, draft.get("lyrics"), check_coverage=True))
    issues.extend(instrument_choice_issues(prompt))
    issues.extend(vocal_direction_issues(prompt, draft["music_mode"], draft["vocal_gender"]))
    issues.extend(music_description_language_issues(draft, brief, user_instruction, language))
    if contains_lyric_instructions(prompt):
        issues.append("音乐提示含核心句保留或押韵改写等作词指令；删除这些非声音要求，保留声音与编排方向。")
    if contains_lyrics(prompt, draft.get("lyrics")):
        locations = [label for field, label in FIELDS if isinstance(brief.get(field), str)
                     and contains_lyrics(brief[field], draft.get("lyrics"))]
        location = f"（{'、'.join(locations)}）" if locations else ""
        issues.append(f"音乐提示包含歌词正文{location}；删除完整或短片段引文，只描述唱段位置、乐句轮廓和声音动作；"
                      "歌词由独立lyrics参数传递。")
    if len(prompt) > MAX_MUSIC_PROMPT_CHARS:
        issues.append(f"完整音乐提示超过1024字符，当前{len(prompt)}，至少减少{len(prompt) - MAX_MUSIC_PROMPT_CHARS}字符；"
                      "精简音乐简报，不截取前缀交付；歌词问题按其反馈修改。")
        issues.extend(music_brief_issues(brief))
    return list(dict.fromkeys(issues))


def _negated_singing_cue(text: str, start: int) -> bool:
    return bool(re.search(r"(?:\b(?:no|not|avoid|without|never)|不要(?:用|使用)?|不(?:用|使用)|禁止)\s*$",
                          text[:start], re.I))


def _has_singing_language_cue(text: str, cues: tuple[str, ...]) -> bool:
    return any(not _negated_singing_cue(text, match.start())
               for cue in cues for match in re.finditer(re.escape(cue), text, re.I))


def _replace_singing_cue(text: str, cue: str, replacement: str) -> str:
    # Correct positive metadata without turning a foreign-language ban into a target-language ban.
    return re.sub(re.escape(cue), lambda match: match[0] if _negated_singing_cue(text, match.start())
                  else replacement, text, flags=re.I)


def compile_music_prompt(brief: dict, *, music_mode: str, vocal_gender: str | None, language: str | None,
                         lyric_structure: str = "", max_length: int = MAX_MUSIC_PROMPT_CHARS,
                         prompt_language: str | None = None) -> str:
    if prompt_language not in {None, "zh", "en"}:
        raise ValueError("unsupported music prompt language")
    values = CompiledMusicBrief.model_validate(brief).model_dump()
    for field, _ in FIELDS:
        values[field] = values[field].strip().rstrip("。；;，,")
        # Drop explicit schema-length labels, never musical bars, lyrics or prose.
        values[field] = re.sub(
            r"^\s*(?:\[|【|（|\()\s*(?:\d+\s*字符上限|(?:上限|最多)\s*\d+\s*字符|"
            r"(?:max(?:imum)?|limit)\s*[:：]?\s*\d+\s*(?:characters?|chars?))\s*(?:\]|】|）|\))\s*",
            "", values[field], flags=re.I)
        if not values[field] and not (field == "vocal" and music_mode == "instrumental"):
            raise ValueError("empty music direction")
    if music_mode == "instrumental":
        values["vocal"] = "纯音乐，无歌唱、无吟唱"
    else:
        if lyric_structure:
            header = f"演唱顺序 {lyric_structure}；编排动态 "
            # A revision can echo this compiler's own header. Remove only an
            # exact matching wrapper; other directions still need review.
            while values["structure"].startswith(header):
                values["structure"] = values["structure"].removeprefix(header)
            values["structure"] = header + values["structure"]
        if vocal_gender in {"male", "female"}:
            label = "男声" if vocal_gender == "male" else "女声"
            if not values["vocal"].startswith(label):
                values["vocal"] = label + "，" + values["vocal"]
        if language in {"zh", "en"}:
            if language == "zh":
                wrong_cues = (("英文歌词", "中文歌词"), ("英语歌词", "中文歌词"),
                              ("英文演唱", "中文演唱"), ("英语演唱", "中文演唱"),
                              ("English lyrics", "Chinese lyrics"), ("lyrics in English", "lyrics in Chinese"),
                              ("English vocals", "Chinese vocals"), ("sing in English", "sing in Chinese"))
                current_cues = ("中文歌词", "Chinese lyrics", "lyrics in Chinese", "Chinese-language lyrics")
                for wrong, correct in wrong_cues:
                    values["vocal"] = _replace_singing_cue(values["vocal"], wrong, correct)
                if not _has_singing_language_cue(values["vocal"], current_cues):
                    values["vocal"] += "，中文歌词"
                if "咬字" not in values["vocal"]:
                    values["vocal"] += "，清晰咬字"
            else:
                wrong_cues = (("中文歌词", "英文歌词"), ("汉语歌词", "英文歌词"),
                              ("普通话歌词", "英文歌词"), ("中文演唱", "英文演唱"),
                              ("汉语演唱", "英文演唱"), ("普通话演唱", "英文演唱"),
                              ("Chinese lyrics", "English lyrics"), ("Mandarin lyrics", "English lyrics"),
                              ("lyrics in Chinese", "lyrics in English"), ("lyrics in Mandarin", "lyrics in English"),
                              ("Chinese vocals", "English vocals"), ("Mandarin vocals", "English vocals"),
                              ("sing in Chinese", "sing in English"))
                current_cues = ("英文歌词", "英语歌词", "English lyrics", "lyrics in English", "English-language lyrics")
                for wrong, correct in wrong_cues:
                    values["vocal"] = _replace_singing_cue(values["vocal"], wrong, correct)
                if not _has_singing_language_cue(values["vocal"], current_cues):
                    values["vocal"] += "，英文歌词，自然重音与清晰发音"
        elif language in LANGUAGE_NAMES:
            target = LANGUAGE_NAMES[language]
            aliases = [(label, ENGLISH_NAMES[code]) for code, label in LANGUAGE_NAMES.items()]
            aliases.extend([('汉语', 'Mandarin'), ('普通话', 'Mandarin'), ('英语', 'English')])
            for label, english in aliases:
                for suffix in ('歌词', '演唱'):
                    values['vocal'] = _replace_singing_cue(values['vocal'], label + suffix, target + suffix)
                for template in ('{} lyrics', 'lyrics in {}', '{} vocals', 'sing in {}'):
                    values['vocal'] = _replace_singing_cue(values['vocal'], template.format(english),
                                                          template.format(ENGLISH_NAMES[language]))
            english = ENGLISH_NAMES[language]
            current_cues = (target + '歌词', target + '演唱', english + ' lyrics',
                            'lyrics in ' + english, english + ' vocals', 'sing in ' + english,
                            english + '-language lyrics')
            if not _has_singing_language_cue(values['vocal'], current_cues):
                values['vocal'] += f'，{target}歌词'
                if not re.search(r'发音|咬字|\b(?:pronunciation|diction|enunciation)\b', values['vocal'], re.I):
                    values['vocal'] += '，自然发音'
    if prompt_language == "en":
        prompt = _english_music_prompt(values, music_mode, vocal_gender, lyric_structure)
    else:
        prompt = "；".join(f"{label}：{values[field]}" for field, label in FIELDS) + "。"
        if values["restrictions"]:
            prompt += "限制：" + "；".join(item.strip().rstrip("。；;，,") for item in values["restrictions"]) + "。"
    if len(prompt) > max_length:
        raise ValueError("music prompt too long")
    return prompt


def _english_music_prompt(values: dict, music_mode: str, vocal_gender: str | None, order: str) -> str:
    if music_mode == "instrumental":
        values["vocal"] = "Instrumental, no singing or humming"
    else:
        label = {"female": "女声", "male": "男声"}.get(vocal_gender)
        if label and values["vocal"].startswith(label + "，"):
            rest = values["vocal"][len(label) + 1:]
            first = re.split(r"[，,；;]", rest, maxsplit=1)[0]
            matching = re.search(r"\b" + vocal_gender + r"\s+(?:voice|vocals?|singer|lead)\b", first, re.I)
            negated = re.search(r"\b(?:not|no|without|never|avoid)\b|不要|不是|不含", first, re.I)
            values["vocal"] = rest if matching and not negated else vocal_gender + " vocal, " + rest
        for old, new in (("英文歌词", "English lyrics"), ("英语歌词", "English lyrics"),
                         ("法语歌词", "French lyrics"), ("俄语歌词", "Russian lyrics"),
                         ("日语歌词", "Japanese lyrics"), ("韩语歌词", "Korean lyrics"),
                         ("自然发音", "natural pronunciation"),
                         ("中文歌词", "Chinese lyrics"), ("自然重音与清晰发音", "natural stress, clear diction"),
                         ("清晰咬字", "clear diction")):
            values["vocal"] = values["vocal"].replace(old, new)
        values["vocal"] = values["vocal"].replace("，", ", ")
    if order:
        header = f"演唱顺序 {order}；编排动态 "
        values["structure"] = "Order " + order + "; " + values["structure"].removeprefix(header)
    values["instruments"] = values["instruments"].replace("：", ":").replace("；", ";")
    labels = (("genre", "Genre"), ("emotion", "Mood"), ("rhythm", "Rhythm"), ("vocal", "Vocal"),
              ("instruments", "Instruments"), ("structure", "Structure"), ("production", "Mix"))
    prompt = "; ".join(f"{label}: {values[field]}" for field, label in labels) + "."
    if values["restrictions"]:
        prompt += " Limits: " + "; ".join(value.strip().rstrip("。；;，,") for value in values["restrictions"]) + "."
    return prompt
