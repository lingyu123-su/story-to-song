"""Render lyric sections and bind the author's unchanged core sentence."""

import re
import unicodedata

SECTION_LABEL = re.compile(r"^\[(?:intro|verse|chorus|pre[- ]?chorus|bridge|outro|interlude|spoken word|主歌|副歌|预副歌|桥段|尾声|前奏|间奏)(?:\s*\d+)?\]$", re.I)

LABELS = {"intro": "Intro", "verse": "Verse", "pre_chorus": "Pre-Chorus", "chorus": "Chorus",
          "bridge": "Bridge", "outro": "Outro", "interlude": "Interlude", "spoken_word": "Spoken Word"}
AUTHOR_SLOT = "{{lyric_message}}"


def rewrite_observation(previous: str, current: str, core: str) -> list[dict]:
    old, new = split_lyric_sections(previous), split_lyric_sections(current)
    if not old or not new or [p['kind'] for p in old['parts']] != [p['kind'] for p in new['parts']]:
        return []
    protected = {line.strip() for line in core.splitlines() if line.strip()}
    def lines(part):
        return [line.strip() for line in part['body'].splitlines()
                if line.strip() not in protected and any(c.isalnum() for c in line)]
    rows = []
    for i, (before, after) in enumerate(zip(old['parts'],new['parts'])):
        a, b = lines(before), lines(after)
        rows.append({'id':f's{i+1}','label':before['label'],'old_noncore_lines':len(a),
                     'retained_old_lines':sum(line in b for line in a),
                     'unchanged':bool(a) and a == b})
    return rows


def rewrite_issues(state: dict) -> list[str]:
    if (state.get('version',2) < 5 or state['input']['target'] != 'lyrics'
            or not state.get('understanding',{}).get('rewrite_all')
            or state.get('answers') and not state.get('scope_after_answers')):
        return []
    rows = rewrite_observation(state['input']['previous_draft']['lyrics'],state['draft']['lyrics'],
                               state['input']['direction'].get('lyric_message',''))
    return [f"作者要求整首重新创作，但{row['label']}（位置{row['id']}）除核心句外的正文仍与旧稿相同；按原始心意重新组织此段，保留指定核心句、关系与音乐。"
            for row in rows if row['unchanged']]


def revision_noop_issues(state: dict) -> list[str]:
    if (state.get('version',2) < 5 or state['input']['target'] != 'lyrics'
            or not state.get('understanding',{}).get('edit_sections')
            or state.get('answers') and not state.get('scope_after_answers')):
        return []
    old=split_lyric_sections(state['input']['previous_draft']['lyrics'])
    new=split_lyric_sections(state['draft']['lyrics'])
    def body(parts):
        return [(part['kind'],part['body'].replace('\r\n','\n').strip()) for part in parts['parts']]
    if not old or not new:
        return []
    before,after=body(old),body(new)
    if before==after:
        return ['本轮理解已选中需要修改的唱段，但实际歌词正文仍与作者上一稿相同；落实本轮具体修订，保留指定核心句和范围外内容，不能只抄回旧词或改歌名。']
    if (state.get('section_noop_guard_v1') is not True or state['understanding'].get('rewrite_all')
            or [part[0] for part in before] != [part[0] for part in after]):
        return []
    core=state['input']['direction'].get('lyric_message','').replace('\r\n','\n').strip()
    selected=state['understanding']['edit_sections']
    # A core-only stanza must not be expanded just to manufacture a change.
    return [f"本轮确定要修改的第{i+1}段{old['parts'][i]['label']}正文仍与作者上一稿相同；落实本段具体修改，保留作者指定原句、范围外内容及已经完成的修改。"
            for i,(a,b) in enumerate(zip(before,after))
            if f's{i+1}' in selected and a==b and any(c.isalnum() for c in a[1].replace(core,''))]


def split_lyric_sections(text: str) -> dict | None:
    """Keep source bytes for unchanged slots; unsupported layouts stay on the full-draft path."""
    if not isinstance(text, str):
        return None
    names = {re.sub(r"[\s_-]", "", label).casefold(): kind for kind, label in LABELS.items()}
    names.update({"主歌":"verse", "副歌":"chorus", "预副歌":"pre_chorus", "桥段":"bridge",
                  "尾声":"outro", "前奏":"intro", "间奏":"interlude"})
    prefix, parts = "", []
    for line in text.splitlines(keepends=True):
        label = line.strip()
        if SECTION_LABEL.fullmatch(label):
            key = re.sub(r"[\s_-]", "", re.sub(r"\d+$", "", label[1:-1])).casefold()
            kind = names.get(key)
            if not kind:
                return None
            parts.append({"kind":kind, "label":label, "header":line, "body":""})
        elif parts:
            parts[-1]["body"] += line
        elif line.strip():
            return None
        else:
            prefix += line
    return {"prefix":prefix,"parts":parts} if 1 <= len(parts) <= 8 else None


def render_lyric_revision(changes: list, base: dict, message: str, *, editable=None) -> tuple[str, str]:
    if not base or len(changes) != len(base["parts"]):
        raise ValueError("invalid section reuse")
    blocks, structure = [], []
    for index, (change, part) in enumerate(zip(changes, base["parts"])):
        if change is None or editable is not None and index not in editable:
            body = part["body"]
            block = part["header"] + body
        else:
            if change["kind"] != part["kind"]:
                raise ValueError("changed section kind")
            rendered, _ = render_lyrics([change], message, bind_matching_text=True)
            body = rendered.partition("\n")[2]
            header = part["header"] if part["header"].endswith(("\n","\r")) else part["header"]+"\n"
            block = header + body + re.search(r"\s*$",part["body"])[0]
            if index < len(changes)-1 and not block.endswith(("\n","\r")):
                block += "\n"
        blocks.append(block)
        count = sum(bool(line.strip()) for line in body.splitlines())
        structure.append(f'{part["label"][1:-1]}（{count}行）')
    return base["prefix"]+"".join(blocks), " → ".join(structure)


def _words(text: str) -> str:
    return "".join(character for character in text
                   if not character.isspace() and unicodedata.category(character)[0] not in {"P", "Z"})


def render_lyrics(sections: list[dict] | None, message: str, *, bind_matching_text: bool = False) -> tuple[str | None, str]:
    if sections is None:
        return None, ""
    blocks, structure = [], []
    core_words = _words(message).lower() if message and bind_matching_text else ""
    verse = 0
    for section in sections:
        label = LABELS[section["kind"]]
        if section["kind"] == "verse":
            verse += 1
            label += f" {verse}"
        lines = [line if isinstance(line, str) else (message or AUTHOR_SLOT) for line in section["lines"]]
        # Bind the writer-placed sentence as-is, including when the model splits
        # it across adjacent lines or changes only case/punctuation/spacing. Never
        # insert missing words, translate, match substrings or append a phrase.
        if core_words:
            bound, index = [], 0
            while index < len(lines):
                if isinstance(lines[index], str):
                    candidate, matched = "", False
                    for end in range(index, len(lines)):
                        if not isinstance(lines[end], str):
                            break
                        candidate += _words(lines[end]).lower()
                        if candidate == core_words:
                            bound.append(message)
                            index = end + 1
                            matched = True
                            break
                        if not core_words.startswith(candidate):
                            break
                    if not matched:
                        bound.append(lines[index])
                        index += 1
                else:
                    bound.append(lines[index])
                    index += 1
            lines = bound
        blocks.append("\n".join([f"[{label}]", *lines]))
        # Source text may itself contain newlines. Preserve it exactly and count
        # the rendered text; never claim line counts from a model's description.
        count = sum(len(line.splitlines()) for line in lines)
        structure.append(f"{label}（{count}行）")
    return "\n\n".join(blocks), " → ".join(structure)
