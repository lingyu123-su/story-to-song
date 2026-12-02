"""Local recall and preference questions without invented events."""
from copy import deepcopy

SOURCE_QUESTIONS = {
    "zh": ("这段故事，你想怎样用在歌里？", ("采用刚才提供的这一幕", "换成我自己的小事", "和我自己的经历结合")),
    "en": ("How would you like to use this scene in the song?", ("Use the scene I just shared", "Write a moment from my own life instead", "Combine the scene with my own experience")),
    "fr": ("Comment souhaitez-vous utiliser cette scène dans la chanson ?", ("Garder la scène que je viens de partager", "Raconter plutôt un moment de ma vie", "Associer cette scène à mon vécu")),
    "ru": ("Как вы хотите использовать эту сцену в песне?", ("Взять уже описанную сцену", "Рассказать вместо неё случай из моей жизни", "Соединить эту сцену с моим опытом")),
    "ja": ("この場面を、曲の中でどのように使いたいですか？", ("今伝えた場面を使いたい", "自分の出来事に置き換えたい", "自分の経験と組み合わせたい")),
    "ko": ("이 장면을 노래에 어떻게 담고 싶나요?", ("방금 나눈 장면을 그대로 쓰고 싶어요", "내가 겪은 작은 일로 바꾸고 싶어요", "이 장면을 내 경험과 함께 담고 싶어요")),
}
SOURCE_MODES = ("adopt", "own", "combine")


def source_question(review, language, *, has_room):
    if not has_room or review["sufficient"] or review["next_focus"] != "source_choice":
        return None
    title, options = SOURCE_QUESTIONS.get(language, SOURCE_QUESTIONS["zh"])
    return {"title": title, "help": "", "options": list(options)}


def latest_source_answer(answers):
    for row in reversed(answers):
        if "_source_choice" in row:
            return row
        for title, options in SOURCE_QUESTIONS.values():
            if row.get("question") == title:
                return row
    return None


def source_selection(answers):
    row = latest_source_answer(answers)
    if row is None:
        return None
    if "_source_choice" in row:
        mode = row["_source_choice"]
        return (SOURCE_MODES.index(mode), row["id"]) if mode in SOURCE_MODES else None
    for title, options in SOURCE_QUESTIONS.values():
        if row.get("question") == title:
            option = row.get("option")
            return (options.index(option), row["id"]) if option in options else None
    return None


def source_answer_tag(question, option, language):
    title, options = SOURCE_QUESTIONS.get(language, SOURCE_QUESTIONS["zh"])
    if question != {"title": title, "help": "", "options": list(options)} or type(option) is not int or not -1 <= option < 3:
        return {}
    return {"_source_choice": SOURCE_MODES[option] if option >= 0 else None}


def complete_source_choice(review, question, answers, option, text, language):
    from .review import review_evidence
    expected = source_question(review, language, has_room=True)
    if not expected or question != expected or type(option) is not int or not 0 <= option < 3 or text.strip() or not answers:
        return None
    if answers[-1].get("option") != expected["options"][option] or answers[-1].get("text", "").strip():
        return None
    result = deepcopy(review)
    for key in ("evidence_repair", "evidence_gaps", "summary_repair", "summary_quote_repair", "summary_boundary_repair", "preference_recheck", "material_state"):
        result.pop(key, None)
    result.update(sufficient=True, next_focus="complete", next_direction="")
    result = review_evidence(result, answers)
    return result if result["sufficient"] else None


MUSIC_QUESTIONS = {
    "zh": ("你希望音乐听起来怎样？", ("轻快、有律动", "克制一些，慢慢展开", "根据这份心意帮我决定")),
    "en": ("How would you like the music to sound?", ("Light, with a sense of rhythm", "Restrained, unfolding gradually", "Choose the sound from what I've shared")),
    "fr": ("Comment aimeriez-vous que ce morceau sonne ?", ("Léger, avec du rythme", "Retenu, en se déployant peu à peu", "Choisissez la musique à partir de ce que j’ai partagé")),
    "ru": ("Какую музыку вам хотелось бы услышать?", ("Лёгкую, с живым ритмом", "Сдержанную, постепенно раскрывающуюся", "Подберите музыку по моей истории")),
    "ja": ("どんな音楽にしたいですか？", ("軽やかでリズムを感じる音楽", "控えめに、ゆっくり広がる音楽", "話した気持ちに合う音楽をおまかせしたい")),
    "ko": ("어떤 느낌의 음악을 원하세요?", ("가볍고 리듬감 있게", "차분하게, 서서히 펼쳐지게", "이야기한 마음에 맞춰서 골라주세요")),
}


def music_question(review, language, *, has_room):
    if (not has_room or review["sufficient"] or review["next_focus"] != "music_expectations"
            or review["music_expectations"] or not review["emotion"] or not review["moments"]
            or not review["details"]):
        return None
    title, options = MUSIC_QUESTIONS.get(language, MUSIC_QUESTIONS["zh"])
    return {"title": title, "help": "", "options": list(options)}


def complete_music_choice(review, question, answers, option, text, language):
    from .review import review_evidence
    expected = music_question(review, language, has_room=True)
    if (not expected or question != expected or type(option) is not int
            or not 0 <= option < len(expected["options"]) or text.strip() or not answers):
        return None
    choice, answer = expected["options"][option], answers[-1]
    if answer.get("option") != choice or answer.get("text", "").strip():
        return None
    result = deepcopy(review)
    result.update(music_expectations=[{"text": choice, "quote": choice, "answer_id": answer["id"]}],
                  sufficient=True, next_focus="complete", next_direction="")
    # Reuse only reviewed, still-literal story evidence; free text needs a fresh review.
    result = review_evidence(result, answers)
    return result if result["sufficient"] else None
