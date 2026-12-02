"""Standalone replacement for the business application's model dispatch."""
from story_to_song.gateway import Gateway, ProviderFailure

ModelRuntimeError = ProviderFailure


def call_provider(message, **kwargs):
    return Gateway().invoke(message, **kwargs)
