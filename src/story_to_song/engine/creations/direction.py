"""Validated direction fields shared by account creation and the Agent."""
from .languages import LANGUAGE_NAMES

MAX_STORY_CHARS = 20_000
MAX_LYRIC_MESSAGE_CHARS = 300
MAX_RECIPIENT_NAME_CHARS = 80
MAX_RELATIONSHIP_CUSTOM_CHARS = 30
MAX_OCCASION_CUSTOM_CHARS = 80
RELATIONSHIP_GROUPS = {"mother": "family", "father": "family", "child": "family", "sibling": "family", "grandparent": "family", "classmate": "friend", "colleague": "other"}

def relationship_custom(value):
    if not isinstance(value, str) or len(value) > MAX_RELATIONSHIP_CUSTOM_CHARS or any(ord(c) < 32 for c in value):
        raise ValueError("invalid relationship custom")
    return value.strip()


def occasion_custom(value):
    if not isinstance(value, str) or len(value) > MAX_OCCASION_CUSTOM_CHARS or any(ord(c) < 32 for c in value):
        raise ValueError("invalid occasion custom")
    return value.strip()


DEFAULT_NAMES = {
    "zh": {"partner": "亲爱的", "family": "家人", "friend": "朋友", "mentor": "敬重的您", "other": "你", "auto": "你"},
    "en": {"partner": "my love", "family": "my family", "friend": "my friend", "mentor": "my mentor", "other": "you", "auto": "you"},
    "fr": {"partner": "mon amour", "family": "ma famille", "friend": "mon ami", "mentor": "mon mentor", "other": "toi", "auto": "toi"},
    "ru": {"partner": "любимый человек", "family": "моя семья", "friend": "мой друг", "mentor": "мой наставник", "other": "ты", "auto": "ты"},
    "ja": {"partner": "大切なあなた", "family": "家族へ", "friend": "友だちへ", "mentor": "お世話になったあなた", "other": "あなた", "auto": "あなた"},
    "ko": {"partner": "사랑하는 당신", "family": "가족에게", "friend": "친구에게", "mentor": "고마운 당신", "other": "당신", "auto": "당신"},
}


def default_recipient_name(relationship, language="zh"):
    names = DEFAULT_NAMES.get(language, DEFAULT_NAMES["zh"])
    return names.get(relationship, names.get(RELATIONSHIP_GROUPS.get(relationship), names["other"])) if isinstance(relationship, str) else names["other"]

DIRECTION_LABELS = {
    "recipient": {"auto": "自动决定", "someone": "送给别人", "self": "写给自己", "pet": "写给宠物"},
    "relationship": {
        "auto": "自动决定", "partner": "伴侣", "family": "家人",
        "friend": "朋友", "mentor": "师长或支持者", "other": "其他重要的人",
        "mother": "妈妈", "father": "爸爸", "child": "孩子", "sibling": "兄弟姐妹",
        "grandparent": "祖辈", "classmate": "同学", "colleague": "同事",
    },
    "occasion": {
        "auto": "自动决定", "daily": "日常心意", "thanks": "表达感谢", "other": "其他场景",
        "birthday": "生日", "relationship_anniversary": "相识纪念日", "wedding_anniversary": "结婚纪念日",
        "mothers_day": "母亲节", "fathers_day": "父亲节", "teachers_day": "教师节", "childrens_day": "儿童节",
        "spring_festival": "春节", "lantern_festival": "元宵节", "dragon_boat": "端午节",
        "mid_autumn": "中秋节", "qixi": "七夕", "valentines_day": "情人节",
        "new_year": "新年 / 元旦", "christmas": "圣诞节", "thanksgiving": "感恩节", "qingming": "清明节",
        "wedding": "婚礼祝福", "graduation": "毕业", "career": "入职 / 升职", "retirement": "退休",
        "reunion": "重逢 / 团聚", "farewell": "分别 / 远行", "recovery": "慰问 / 康复", "memorial": "思念与纪念",
    },
    "music_style": {'auto': '自动选择', 'pop': '流行', 'folk': '民谣', 'rock': '摇滚', 'rnb': 'R&B', 'chinese': '国风', 'jazz': '爵士', 'electronic': '电子', 'hiphop': '说唱', 'indie': '独立音乐', 'soul': '灵魂乐', 'blues': '蓝调', 'funk': '放克', 'classical': '古典 / 室内乐', 'bossa': '波萨诺瓦', 'latin': '拉丁', 'ambient': '氛围 / 新世纪', 'cinematic': '电影配乐', 'country': '乡村'},
    "music_mode": {"auto": "自动决定", "lyrics": "带歌词", "instrumental": "纯音乐"},
    "lyric_language": {"auto": "自动决定", **LANGUAGE_NAMES},
    "vocal_type": {"auto": "自动决定", "male": "男声", "female": "女声"},
    "intent": {
        "auto": "自动决定", "cherish": "爱与珍视", "thanks": "感谢",
        "longing": "思念", "encourage": "鼓励", "memory": "纪念",
    },
    "mood": {
        "auto": "自动决定", "gentle": "温柔安静", "bright": "明亮轻快",
        "nostalgic": "怀旧温暖", "playful": "俏皮自在", "steady": "平静坚定",
    },
    "instruments": {
        "auto": "自动决定", "piano": "钢琴", "guitar": "木吉他",
        "strings": "弦乐", "percussion": "轻打击乐",
    },
    "tempo": {"auto": "自动决定", "slow": "舒缓", "mid": "中速", "upbeat": "轻快"},
    "expression_tone": {"light": "轻松一点，只想让对方开心", "direct": "直接一点，让对方感受到心意"},
}


def validate_direction(value, *, allow_legacy=False):
    if not isinstance(value, dict) or set(value) - (set(DIRECTION_LABELS) | {"love_moment", "lyric_message", "recipient_name", "interface_language", "relationship_custom", "occasion_custom"}):
        raise ValueError("invalid direction")

    story = value.get("love_moment")
    if not isinstance(story, str) or not story.strip() or len(story) > MAX_STORY_CHARS:
        raise ValueError("invalid love moment")

    direction = {"love_moment": story.strip()}
    if "occasion_custom" in value:
        custom = occasion_custom(value["occasion_custom"])
        direction["occasion_custom"] = custom if value.get("recipient") == "someone" and value.get("occasion") == "other" else ""
    if "relationship_custom" in value:
        custom = relationship_custom(value["relationship_custom"])
        direction["relationship_custom"] = custom if value.get("recipient") == "someone" and value.get("relationship") == "other" else ""
    if 'interface_language' in value:
        language = value['interface_language']
        if not isinstance(language, str) or language not in LANGUAGE_NAMES:
            raise ValueError('invalid interface language')
        direction['interface_language'] = language
    message = value.get("lyric_message", "")
    if not isinstance(message, str) or len(message) > MAX_LYRIC_MESSAGE_CHARS:
        raise ValueError("invalid lyric message")
    direction["lyric_message"] = message.replace("\r\n", "\n").strip()
    name = value.get("recipient_name", "")
    if not isinstance(name, str) or len(name) > MAX_RECIPIENT_NAME_CHARS or any(ord(char) < 32 for char in name):
        raise ValueError("invalid recipient name")
    direction["recipient_name"] = name.strip() if value.get("recipient") in ("someone", "pet") else ""
    if value.get("recipient") == "pet" and not direction["recipient_name"]:
        raise ValueError("missing pet name")
    if value.get("recipient") == "someone" and not direction["recipient_name"] and not allow_legacy:
        direction["recipient_name"] = default_recipient_name(value.get("relationship"), value.get("interface_language", "zh"))
    for field, labels in DIRECTION_LABELS.items():
        choice = value.get(field)
        if choice is not None and (not isinstance(choice, str) or choice not in labels):
            raise ValueError(f"invalid {field}")
        direction[field] = choice

    # New forms delegate these decisions; keep explicit historical choices readable.
    for field in ('mood', 'instruments', 'tempo', 'music_style'):
        if direction[field] is None:
            direction[field] = 'auto'

    if direction["recipient"] in {"self", "pet"}:
        direction["relationship"] = None
    if direction["recipient"] != "someone":
        direction["occasion"] = None
        direction["expression_tone"] = None
    elif "occasion" not in value:
        # Older private creations predate this field. Do not invent a holiday.
        direction["occasion"] = "auto"
    if direction["music_mode"] == "instrumental":
        if direction["lyric_message"]:
            raise ValueError("lyric message requires lyrics")
        direction["lyric_language"] = None
        direction["vocal_type"] = None

    required = {"recipient", "music_mode"}
    if direction["recipient"] not in {"self", "pet"}:
        required.update({"relationship", "intent"})
    if direction["recipient"] == "someone":
        required.add("occasion")
        if not allow_legacy:
            required.add("expression_tone")
    if direction["music_mode"] != "instrumental":
        required.update({"lyric_language", "vocal_type"})
    if any(direction[field] is None for field in required):
        raise ValueError("incomplete direction")
    return direction
