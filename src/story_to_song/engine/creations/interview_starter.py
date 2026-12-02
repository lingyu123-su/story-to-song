"""Immediate intention choices; personal memories are explored after the author answers."""

from story_to_song.engine.agents.interview.contracts import QUESTION_OPTION_COUNT

COPY = {
    "zh": {
        "self_care": "我想对自己温柔一点。", "self_growth": "我想肯定自己走过的路。",
        "title": "你想借这首歌表达什么？", "self_title": "这首歌，你想对自己说些什么？",
        "cherish": "我想表达对对方的珍视。", "closeness": "我想表达这份亲近与在意。",
        "joy": "我想把这份关系里的快乐唱出来。", "thanks": "我想认真说一声谢谢。",
        "respect": "我想表达欣赏与敬意。", "wishes": "我想送上真诚的祝福。",
        "birthday": "我想送上一份生日祝福。", "memory": "我想珍惜一起走过的时光。",
        "festival": "我想送上一份节日的心意。", "celebrate": "我想表达祝贺，庆祝新的阶段。",
        "care": "我想送去一点安慰与鼓励。", "miss": "我想好好表达思念。",
        "self_joy": "我想留住日常里小小的快乐。", "self_curiosity": "我想珍惜自己的好奇心。",
        "self_quirks": "我想喜欢自己独特、可爱的一面。",
    },
    "en": {
        "self_care": "I want to be kinder to myself.", "self_growth": "I want to recognise how far I have come.",
        "title": "What would you like this song to express?", "self_title": "What would you like to say to yourself through this song?",
        "cherish": "I want to express how much this person means to me.", "closeness": "I want to express closeness and care.",
        "joy": "I want to celebrate the joy in this relationship.", "thanks": "I want to say a heartfelt thank you.",
        "respect": "I want to express appreciation and respect.", "wishes": "I want to send my sincere good wishes.",
        "birthday": "I want to send a birthday wish.", "memory": "I want to cherish our time together.",
        "festival": "I want to send a warm holiday greeting.", "celebrate": "I want to offer congratulations on a new chapter.",
        "care": "I want to offer comfort and encouragement.", "miss": "I want to express how much I miss this person.",
        "self_joy": "I want to keep the little joys of everyday life.", "self_curiosity": "I want to cherish my curiosity.",
        "self_quirks": "I want to appreciate my own endearing quirks.",
    },
    "fr": {
        "self_care": "Je veux être plus tendre avec moi-même.", "self_growth": "Je veux reconnaître le chemin que j’ai parcouru.",
        "title": "Que souhaitez-vous exprimer à travers cette chanson ?", "self_title": "Que souhaitez-vous vous dire à travers cette chanson ?",
        "cherish": "Je veux dire combien cette personne compte pour moi.", "closeness": "Je veux exprimer ma proximité et mon affection.",
        "joy": "Je veux chanter la joie de cette relation.", "thanks": "Je veux dire un merci sincère.",
        "respect": "Je veux exprimer mon estime et mon respect.", "wishes": "Je veux adresser mes vœux les plus sincères.",
        "birthday": "Je veux souhaiter un bel anniversaire.", "memory": "Je veux chérir les moments partagés.",
        "festival": "Je veux adresser une chaleureuse pensée pour les fêtes.", "celebrate": "Je veux célébrer une nouvelle étape et présenter mes félicitations.",
        "care": "Je veux apporter du réconfort et des encouragements.", "miss": "Je veux exprimer combien cette personne me manque.",
        "self_joy": "Je veux garder les petites joies du quotidien.", "self_curiosity": "Je veux chérir ma curiosité.",
        "self_quirks": "Je veux apprécier mes petites singularités attachantes.",
    },
    "ru": {
        "self_care": "Я хочу относиться к себе бережнее.", "self_growth": "Я хочу признать ценность пройденного пути.",
        "title": "Что вы хотите выразить этой песней?", "self_title": "Что вы хотите сказать себе этой песней?",
        "cherish": "Я хочу сказать, как много этот человек для меня значит.", "closeness": "Я хочу выразить близость и заботу.",
        "joy": "Я хочу передать радость, которую дарят эти отношения.", "thanks": "Я хочу от души сказать спасибо.",
        "respect": "Я хочу выразить признательность и уважение.", "wishes": "Я хочу передать искренние добрые пожелания.",
        "birthday": "Я хочу поздравить с днём рождения.", "memory": "Я хочу бережно сохранить наши общие воспоминания.",
        "festival": "Я хочу передать тёплое праздничное поздравление.", "celebrate": "Я хочу поздравить с новым этапом жизни.",
        "care": "Я хочу поддержать и ободрить.", "miss": "Я хочу выразить, как мне не хватает этого человека.",
        "self_joy": "Я хочу сохранить маленькие радости повседневной жизни.", "self_curiosity": "Я хочу дорожить своим любопытством.",
        "self_quirks": "Я хочу с теплом принять свои милые особенности.",
    },
    "ja": {
        "self_care": "自分にもう少し優しくしたいです。", "self_growth": "これまで歩んできた自分を認めたいです。",
        "title": "この歌で、どんな気持ちを伝えたいですか？", "self_title": "この歌で、自分にどんな言葉をかけたいですか？",
        "cherish": "相手を大切に思う気持ちを伝えたいです。", "closeness": "親しみと気遣いを伝えたいです。",
        "joy": "この関係の中にある楽しさを歌にしたいです。", "thanks": "心からありがとうと伝えたいです。",
        "respect": "感心している気持ちや敬意を伝えたいです。", "wishes": "心からの祝福を贈りたいです。",
        "birthday": "誕生日のお祝いを伝えたいです。", "memory": "一緒に過ごした時間を大切にしたいです。",
        "festival": "季節のお祝いに、温かな気持ちを贈りたいです。", "celebrate": "新しい門出をお祝いしたいです。",
        "care": "いたわりや励ましの気持ちを届けたいです。", "miss": "会いたい気持ちや懐かしく思う気持ちを伝えたいです。",
        "self_joy": "日々の小さな楽しさを残したいです。", "self_curiosity": "自分の好奇心を大切にしたいです。",
        "self_quirks": "自分らしい、ちょっと愛おしいところを大切にしたいです。",
    },
    "ko": {
        "self_care": "나 자신에게 조금 더 다정해지고 싶어요.", "self_growth": "지금까지 걸어온 나의 길을 인정하고 싶어요.",
        "title": "이 노래로 어떤 마음을 전하고 싶나요?", "self_title": "이 노래로 자신에게 어떤 말을 건네고 싶나요?",
        "cherish": "상대를 얼마나 소중히 여기는지 전하고 싶어요.", "closeness": "가까운 마음과 관심을 전하고 싶어요.",
        "joy": "이 관계에서 느끼는 즐거움을 노래하고 싶어요.", "thanks": "진심으로 고맙다고 말하고 싶어요.",
        "respect": "좋게 생각하는 마음과 존경을 전하고 싶어요.", "wishes": "진심 어린 축복을 전하고 싶어요.",
        "birthday": "생일 축하의 마음을 전하고 싶어요.", "memory": "함께한 시간을 소중히 간직하고 싶어요.",
        "festival": "명절이나 기념일에 따뜻한 마음을 전하고 싶어요.", "celebrate": "새로운 시작을 축하하고 싶어요.",
        "care": "위로와 응원을 전하고 싶어요.", "miss": "그리운 마음을 전하고 싶어요.",
        "self_joy": "일상의 작은 즐거움을 간직하고 싶어요.", "self_curiosity": "나의 호기심을 소중히 여기고 싶어요.",
        "self_quirks": "나만의 독특하고 사랑스러운 면을 아끼고 싶어요.",
    },
}

OCCASIONS = {
    "birthday": "birthday", "thanks": "thanks", "thanksgiving": "thanks",
    "mothers_day": "thanks", "fathers_day": "thanks", "teachers_day": "respect",
    "relationship_anniversary": "memory", "wedding_anniversary": "memory",
    "wedding": "celebrate", "graduation": "celebrate", "career": "celebrate", "retirement": "celebrate",
    "reunion": "closeness", "farewell": "wishes", "recovery": "care", "memorial": "miss", "qingming": "miss",
    **dict.fromkeys(("childrens_day", "spring_festival", "lantern_festival", "dragon_boat", "mid_autumn",
                     "qixi", "valentines_day", "new_year", "christmas"), "festival"),
}


def starter_question(direction):
    copy = COPY[direction.get("interface_language", "zh")]
    if direction["recipient"] == "self":
        keys = ("self_joy", "self_curiosity", "self_quirks", "self_care", "self_growth")
        title = copy["self_title"]
    else:
        relation = direction.get("relationship")
        if relation in {"mentor", "colleague"}:
            choices = ("thanks", "respect", "wishes")
        elif relation in {"family", "mother", "father", "child", "sibling", "grandparent"}:
            choices = ("closeness", "thanks", "joy")
        elif relation in {"friend", "classmate"}:
            choices = ("joy", "thanks", "cherish")
        else:
            choices = ("cherish", "joy", "thanks")
        occasion = OCCASIONS.get(direction.get("occasion"))
        keys = list(dict.fromkeys(([occasion] if occasion else []) + list(choices) + ["memory", "care", "respect", "cherish", "joy", "thanks", "wishes"]))[:QUESTION_OPTION_COUNT]
        title = copy["title"]
    return {"phase": "emotion", "option_kind": "preference", "title": title,
            "help": "", "options": [copy[key] for key in keys]}
