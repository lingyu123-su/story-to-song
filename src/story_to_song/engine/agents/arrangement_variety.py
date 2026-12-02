"""Private guidance for new arrangements, separate from author material."""

import re

_STARTING_POINTS = (
    "以低频与律动组织全曲：让有音高的低频或手打节奏提供主题脉冲，主奏从空拍进入。",
    "以前景的起音与尾音组织全曲：先试拉弦、簧片、吹管或电子长音承担主旋律，短音声部搭配。",
    "以和声织体组织全曲：从交错短击、轮廓延音或复调线条出发，建立有辨识度的和声底座。",
    "以两组声部的应答组织全曲：不同音色承担问句和答句，并在间奏交换职责。",
)
_MAIN_ROLE = re.compile(r"^\s*(?:主[乐楽]器|main(?:\s+instrument)?\b)", re.IGNORECASE)
_INSTRUMENT_NAME = re.compile(r"[\w ()（）·.-]{1,48}")


def arrangement_variety(job_key, recent_rosters=()):
    """Use up to four distinct main combinations from the author's other works."""
    recent = []
    seen = set()
    for roster in recent_rosters:
        if not isinstance(roster, list):
            continue
        names = []
        for item in roster[:9]:
            if not isinstance(item, dict):
                continue
            name, role = item.get("name"), item.get("role")
            if (isinstance(name, str) and name.strip() and _INSTRUMENT_NAME.fullmatch(name)
                    and isinstance(role, str) and _MAIN_ROLE.match(role)):
                names.append(name)
        key = frozenset(name.casefold() for name in names)
        if key and key not in seen:
            recent.append(names)
            seen.add(key)
        if len(recent) == 4:
            break
    return {"starting_point": _STARTING_POINTS[job_key.int % len(_STARTING_POINTS)],
            "recent_main_combinations": recent}
