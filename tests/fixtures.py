"""Shared synthetic routing fixtures and named public-domain lyric controls."""

from story_to_song.engine.agents.fidelity import audit_lines
from story_to_song.engine.agents.service import prepare_input as current_input

def prepare_input(*args, **kwargs):
    # Existing cases explicitly preserve v3 checkpoint/strict-review coverage.
    state = current_input(*args, **kwargs)
    state["version"] = 3
    state.pop("core_translation_v1", None)
    return state


def protocol_input(*args, **kwargs):
    """A pre-translation v5 checkpoint, for existing protocol regression cases."""
    state = current_input(*args, **kwargs)
    state.pop("core_translation_v1", None)
    return state


VALID_DIRECTION = {
    "love_moment": "那天你陪我在车站等到很晚。", "recipient": "someone", "relationship": "friend",
    "music_mode": "lyrics", "lyric_language": "zh", "vocal_type": "female", "intent": "thanks",
    "mood": "gentle", "instruments": "piano", "tempo": "slow",
}


UNDERSTANDING = {"summary": "你想记下朋友的陪伴。", "facts": ["朋友陪你在车站等到很晚。"], "ambiguities": []}


UNDERSTANDING_V4 = {**UNDERSTANDING, "personal_response_evidence": "那天你陪我在车站等到很晚。"}


UNDERSTANDING_V3 = {"summary": UNDERSTANDING["summary"], "facts": [{"statement": UNDERSTANDING["facts"][0],
                     "evidence": VALID_DIRECTION["love_moment"]}], "feelings": [], "boundaries": [], "ambiguities": []}


QUESTION = {"id": "q1", "title": "你最想留下哪种感受？", "help": "让表达更接近你的心意。",
            "options": [{"value": "thanks", "label": "感谢陪伴"}, {"value": "cherish", "label": "珍视这段友情"}]}


BRIEF = {"genre": "细腻的原声流行", "emotion": "从克制走向温暖，再安静收束", "rhythm": "舒缓的稳定律动", "vocal": "贴近、自然短句和清晰咬字",
         "instruments": "钢琴铺底，贝斯支撑，弦乐在副歌进入", "structure": "稀疏主歌、展开副歌、安静尾声", "production": "温暖低频，声部分离，为主旋律留空间", "restrictions": []}


PLAN = {"intent": "感谢陪伴", "structure": "简短的主歌与副歌", "details": ["在车站等候"], "boundaries": ["不推断对方感受"],
        "music_mode": "lyrics", "vocal_gender": "female", "music_brief": BRIEF, "lyric_outline": "围绕作者珍视陪伴的感受。"}


DRAFT = {"song_title": "等到很晚", "understanding": "我想记住朋友的陪伴。", "lyrics": "你陪我等到很晚\n这一刻我一直珍惜",
         "music_prompt": "舒缓钢琴，温柔女声。", "music_mode": "lyrics", "vocal_gender": "female"}


COMBINED = {"plan": PLAN, "draft": DRAFT}


def generated(plan=PLAN, draft=DRAFT):
    lines = None if draft["lyrics"] is None else [
        {"source": "lyric_message"} if line == "{{lyric_message}}" else line
        for line in draft["lyrics"].splitlines() if line.strip() and not line.startswith("[")]
    return {**{key: value for key, value in plan.items() if key in {"music_mode", "vocal_gender", "music_brief", "lyric_outline"}},
            "song_title": draft.get("song_title", "等到很晚"), "understanding": draft["understanding"],
            "lyrics": [{"kind": "verse", "lines": lines}] if lines else None}


MODEL_COMBINED = generated()


MODEL_DIRECTED = {**MODEL_COMBINED, "music_brief": {**BRIEF, "instruments": [
    {"name": "钢琴", "role": "和声与节奏铺底"}, {"name": "贝斯", "role": "支撑低频"}]}}


MODEL_LAYERED = {**MODEL_DIRECTED, "music_brief": {**MODEL_DIRECTED["music_brief"], "instruments": [
    *MODEL_DIRECTED["music_brief"]["instruments"],
    {"name": "弦乐", "role": "副歌进入，扩展和声色彩"},
    {"name": "打击乐", "role": "第二遍副歌轻入，尾声退出"}]}}

MID_AUTUMN = "[Verse 1]\n暮云收尽溢清寒\n银汉无声转玉盘\n[Chorus]\n此生此夜不长好\n明月明年何处看？"


WANG_LUN = "[Verse]\n李白乘舟将欲行\n忽闻岸上踏歌声\n桃花潭水深千尺\n不及汪伦送我情"


def approval_for(state):
    # Mock craft judgments test routing only; these are not lyric-quality proof.
    wanted_lyrics = state["draft"]["music_mode"] == "lyrics" and state["input"]["target"] != "prompt"
    craft = {"lyrics": {"passed": True, "note": "模拟歌词工艺结论"} if wanted_lyrics else None,
             "music_prompt": {"passed": True, "note": "模拟音乐提示结论"} if state["input"]["target"] != "lyrics" else None}
    return {"passed": True, "issues": [], "rhyme_claims": [], "craft_checks": craft, "fact_checks": [
        {"id": row["id"], "kind": "fact", "supported": True,
         "evidence": [state["input"]["direction"]["love_moment"]], "reason": ""}
        for row in audit_lines(state["draft"])
    ]}
