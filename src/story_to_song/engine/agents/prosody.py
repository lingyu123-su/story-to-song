"""Validate review scope and rhyme annotations, not literary quality."""

from typing import Literal

# Based on the pinned lw-mandarin/reference.md §1 tables. Spellings such as
# ui/uei are aliases. Near-rhyme, dialect, singing and tone remain human/model
# judgments; this table must not become a universal rhyme acceptance rule.
RhymeFamily = Literal["发花", "梭波", "乜斜", "一七", "灰堆", "怀来", "姑苏",
                      "油求", "遥条", "言前", "人辰", "江阳", "中东"]
RHYME_FINALS = {
    "发花": {"a", "ia", "ua"}, "梭波": {"o", "e", "uo"},
    "乜斜": {"ie", "ue", "üe"}, "一七": {"i", "ü", "er", "-i"},
    "灰堆": {"ei", "ui", "uei"}, "怀来": {"ai", "uai"}, "姑苏": {"u"},
    "油求": {"ou", "iu", "iou"}, "遥条": {"ao", "iao"},
    "言前": {"an", "ian", "uan", "üan"},
    "人辰": {"en", "in", "un", "uen", "ün", "üen"},
    "江阳": {"ang", "iang", "uang"}, "中东": {"eng", "ing", "ueng", "ong", "iong"},
}


def check_rhyme_claims(claims: list[dict], observations: dict) -> list[str]:
    """Reject incompatible endings, while leaving rhyme judgment to the reviewer.

    The model can misname a rhyme family even when the actual endings clearly
    share another one. That bookkeeping error should not send good lyrics back
    through planning; the independent craft review still judges the writing.
    """
    lines = {}
    for section in observations["sections"]:
        for identifier, ending, candidates in zip(section["line_ids"], section["endings"],
                                                   section["final_candidates"], strict=True):
            lines[identifier] = (ending, set(candidates))
    issues = []
    for claim in claims:
        ids = claim["lines"]
        if len(ids) != len(set(ids)) or any(identifier not in lines for identifier in ids):
            issues.append("押韵审核引用了重复或不存在的歌词行，须按本轮实际line_ids核对。")
            continue
        allowed = RHYME_FINALS[claim["family"]]
        candidates = [lines[identifier][1] for identifier in ids]
        mismatches = [f"{identifier}（{lines[identifier][0]}）" for identifier, finals in zip(ids, candidates, strict=True)
                      if not (finals & allowed)]
        # A wrong label is not a failed rhyme if the actual line endings have
        # one unambiguous shared family. The LLM still reviews the sounded text.
        other_common_families = [
            family for family, family_finals in RHYME_FINALS.items()
            if family != claim["family"] and all(finals & family_finals for finals in candidates)
        ]
        if mismatches and len(other_common_families) != 1:
            issues.append(f"同辙声明“{claim['family']}”与实际句末韵母候选不符或无法确认："
                          f"{'、'.join(mismatches)}。核对实际读音与韵式；近韵或破韵不得冒称同辙。")
    return list(dict.fromkeys(issues))


def review_scope(draft: dict, target: str) -> dict[str, bool]:
    return {"lyrics": draft["music_mode"] == "lyrics" and target != "prompt",
            "music_prompt": target != "lyrics"}


def check_craft_review(result: dict, draft: dict, target: str) -> list[str]:
    """An overall verdict cannot waive a missing/negative applicable craft check."""
    scope = review_scope(draft, target)
    issues = []
    for key, label in (("lyrics", "歌词结构与韵律"), ("music_prompt", "实际音乐提示词")):
        if not scope[key]:
            continue
        decision = result["craft_checks"][key]
        if decision is None:
            issues.append(f"审核缺少{label}的独立结论，不能仅凭整体结论通过。")
        elif not decision["passed"]:
            explained = result.get("passed") is False and any(
                isinstance(issue, dict) and issue.get("area") == key
                and isinstance(issue.get("reason"), str) and issue["reason"].strip()
                for issue in result.get("issues", []))
            if not explained:
                issues.append(f"{label}：{decision['note']}")
    return issues
