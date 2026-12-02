"""Bind one singing-language version while retaining the author's source text."""

from story_to_song.engine.creations.languages import LANGUAGE_NAMES


def original_core(state):
    source = state['input']
    return source.get('original_lyric_message', source['direction'].get('lyric_message', ''))


def translation_needed(state):
    return (state.get('core_translation_v1') is True and bool(original_core(state))
            and state['input']['target'] != 'prompt' and not state.get('lyric_message_binding'))


def checked_translation(state, value, language):
    from .fidelity import lyric_language_issues
    if not isinstance(value, dict) or not isinstance(value.get('text'), str):
        raise ValueError('invalid core translation')
    original = original_core(state)
    text, source_language = value['text'], value.get('source_language')
    if not isinstance(source_language, str):
        raise ValueError('invalid core source language')
    if (source_language not in {*LANGUAGE_NAMES, 'other', 'mixed', 'und'}
            or not isinstance(language, str) or language not in LANGUAGE_NAMES or not text.strip() or len(text) > 2000
            or not any(char.isalnum() for char in text)):
        raise ValueError('invalid core translation')
    if source_language in {language, 'und'}:
        if text != original:
            raise ValueError('same-language core must remain unchanged')
    elif text == original:
        raise ValueError('cross-language core requires translation')
    if source_language != 'und' and lyric_language_issues({'music_mode': 'lyrics', 'lyrics': text}, language,
                            recipient_name=state['input']['direction'].get('recipient_name', '')):
        raise ValueError('core translation language mismatch')
    return {'source': original, 'text': text, 'source_language': source_language, 'language': language}


def bind_translation(state, binding):
    """The persisted Creation direction is never changed by this derived binding."""
    source = state['input']
    if not isinstance(binding, dict) or binding.get('source') != original_core(state):
        raise ValueError('core translation source mismatch')
    selected = source['direction'].get('lyric_language')
    if selected in LANGUAGE_NAMES and selected != binding.get('language'):
        raise ValueError('core translation target mismatch')
    binding = checked_translation(state, binding, binding.get('language'))
    state['lyric_message_binding'] = binding
    state['input'] = {**source, 'original_lyric_message': binding['source'],
        'direction': {**source['direction'], 'lyric_message': binding['text'], 'lyric_language': binding['language']},
        'direction_labels': {**source.get('direction_labels', {}), 'lyric_message': binding['text'],
                             'lyric_language': LANGUAGE_NAMES[binding['language']]}}
