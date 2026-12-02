"""Bind reviewer references to delivered text; meaning remains a judgment."""

from .fidelity import audit_lines
from .prosody import review_scope


def evidence_for_review(draft: dict, target: str) -> list[dict]:
    scope = review_scope(draft, target)
    rows = []
    if scope['lyrics']:
        if draft.get('song_title'):
            rows.append({'id': 'song_title', 'area': 'lyrics', 'text': draft['song_title']})
        rows.extend({**row, 'area': 'lyrics'} for row in audit_lines(draft, include_understanding=False))
    return rows


def bind_review_evidence(issues: list, evidence: list[dict]) -> list:
    by_id = {row['id']: row for row in evidence}
    bound = []
    for issue in issues:
        if not isinstance(issue, dict) or 'evidence_ids' not in issue:
            # Stored v5 replies predate the native reference contract.
            bound.append(issue)
            continue
        ids = issue['evidence_ids']
        if not ids or len(ids) != len(set(ids)) or any(
                key not in by_id or by_id[key]['area'] != issue['area'] for key in ids):
            raise ValueError('review evidence outside current scope')
        quotes = '\n'.join(by_id[key]['text'] for key in ids)
        bound.append({**issue, 'reason': f'{quotes}\n{issue["reason"]}'})
    return bound


def lyric_edit_scope_for_review(state: dict) -> dict | None:
    """Describe the writer's applied scope; never suppress global quality checks."""
    if state.get("version", 2) < 5 or state["input"]["target"] != "lyrics":
        return None
    from .contracts import lyric_revision_base, lyric_revision_scope
    from .lyrics import split_lyric_sections
    payload = {"input": state["input"], "context": {
        "understanding": state.get("understanding", {}), "answers": state.get("answers", []),
        "scope_after_answers": state.get("scope_after_answers", False),
        "rewrite_all": state.get("understanding", {}).get("rewrite_all", False)}}
    base = lyric_revision_base(payload)
    current = split_lyric_sections(state["draft"].get("lyrics"))
    if not base or not current or [p["kind"] for p in base["parts"]] != [p["kind"] for p in current["parts"]]:
        return None
    editable = lyric_revision_scope(payload)
    if editable is None:
        return None
    return {"keep_title": state["understanding"].get("keep_title", False),
        "sections": [{"id": f"s{i+1}", "label": after["label"], "editable": i in editable,
            "changed": before["body"].replace("\r\n", "\n").strip() != after["body"].replace("\r\n", "\n").strip()}
            for i, (before, after) in enumerate(zip(base["parts"], current["parts"], strict=True))]}


def locked_lyric_text_blocked(issues: list, draft: dict, scope: dict | None, evidence: list) -> bool:
    """Stop rejections confined to a locked title or text-only locked lines."""
    from .lyrics import split_lyric_sections
    current = split_lyric_sections(draft.get('lyrics'))
    if not scope or not current or len(scope['sections']) != len(current['parts']):
        return False
    # A title-only objection cannot authorize renaming the author's locked title.
    if scope.get('keep_title') is True and any(
            isinstance(issue, dict) and issue.get('area') == 'lyrics'
            and issue.get('dependency') in {'text', 'text_or_music'}
            and issue.get('evidence_ids') == ['song_title'] for issue in issues):
        return True
    locked = {i for i, section in enumerate(scope['sections'])
              if not section['editable'] and not section['changed']}
    if not locked:
        return False
    locations = {}
    for i, part in enumerate(current['parts']):
        for line in part['body'].splitlines():
            if line.strip():
                locations.setdefault(line.strip(), set()).add(i)
    by_id = {row['id']: row['text'] for row in evidence
             if row['area'] == 'lyrics' and row['id'] != 'song_title'}
    for issue in issues:
        if (not isinstance(issue, dict) or issue.get('area') != 'lyrics'
                or issue.get('dependency') != 'text' or not issue.get('evidence_ids')):
            continue
        ids = issue['evidence_ids']
        if 'song_title' in ids:
            if scope.get('keep_title') is not True:
                continue
            ids = [key for key in ids if key != 'song_title']
        texts = [by_id.get(key) for key in ids]
        # Deduplicated evidence may occur in editable and locked sections; keep that case open.
        if all(text in locations and locations[text] <= locked for text in texts):
            return True
    return False


def text_rejection_hash(state: dict, *, include_title: bool) -> str:
    """Only unchanged author material and text can preserve a text-only rejection."""
    import hashlib
    import json
    from .fidelity import author_sources
    content = {"input": state["input"], "author_sources": author_sources(state["input"], state),
               "lyrics": state["draft"].get("lyrics")}
    if include_title:
        content["song_title"] = state["draft"].get("song_title")
    return hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
