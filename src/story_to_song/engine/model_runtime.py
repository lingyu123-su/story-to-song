"""Credential-isolated provider process; it deliberately has no Django imports."""

import json
import os
import sys

import httpx

from story_to_song.engine.agents.providers.siliconflow import ProviderResponseError, validate_review_model, HTTP_TIMEOUT_SECONDS as AGENT_TIMEOUT
from story_to_song.engine.generations.providers.mureka import MurekaError, query_music, submit_music, submit_remix, HTTP_TIMEOUT_SECONDS as MUSIC_TIMEOUT


def dispatch(message: dict) -> dict:
    provider = message.get("provider")
    operation = message.get("operation")
    timeout = AGENT_TIMEOUT if provider == "siliconflow" else MUSIC_TIMEOUT
    if provider == "siliconflow" and operation == "agent_stage":
        key = os.environ.get("SILICONFLOW_API_KEY", "")
        if not key:
            raise ProviderResponseError("provider_not_configured")
        payload = message.get("payload")
        if not isinstance(payload, dict):
            raise ProviderResponseError("invalid_provider_request")
        from story_to_song.engine.agents.runtime import run_stage
        options = {}
        if message.get("stream_preview") is True:
            if message.get("stage") not in {"understanding", "planning_generation", "review_craft"} or payload.get("version", 2) < 5:
                raise ProviderResponseError("invalid_provider_request")
            from story_to_song.engine.agents.preview import checked_preview

            def publish(value):
                sys.stdout.write(json.dumps({"preview": checked_preview(value)}, ensure_ascii=False, separators=(",", ":")) + "\n")
                sys.stdout.flush()

            options["on_preview"] = publish
        if "model_id" in message:
            try:
                validate_review_model(message["model_id"])
            except ValueError as exc:
                raise ProviderResponseError("invalid_provider_request") from exc
            return run_stage(message.get("stage"), payload, key, timeout, model_id=message["model_id"], **options)
        return run_stage(message.get("stage"), payload, key, timeout, **options)
    if provider == "mureka" and operation in {"submit_music", "submit_remix"}:
        key = os.environ.get("MUREKA_API_KEY", "")
        if not key:
            raise MurekaError("provider_not_configured")
        revision = message.get("revision")
        if not isinstance(revision, dict):
            raise MurekaError("invalid_provider_request")
        if operation == 'submit_remix':
            return submit_remix(key, timeout, revision, message.get('song_id'), message.get('prompt'))
        return submit_music(key, timeout, revision)
    if provider == "mureka" and operation == "query_music":
        key = os.environ.get("MUREKA_API_KEY", "")
        if not key:
            raise MurekaError("provider_not_configured")
        kind = message.get("kind")
        task_id = message.get("task_id")
        if kind not in {"lyrics", "song", "instrumental"} or not isinstance(task_id, str):
            raise MurekaError("invalid_provider_request")
        return query_music(key, timeout, kind, task_id)
    raise ValueError("unsupported provider operation")


def main() -> int:
    try:
        request = json.load(sys.stdin)
        if not isinstance(request, dict):
            raise ValueError("invalid request")
        result = dispatch(request)
        response = {"ok": True, "result": result}
    except (ProviderResponseError, MurekaError) as exc:
        response = {"ok": False, "code": exc.code, "uncertain": exc.uncertain}
        if isinstance(exc, ProviderResponseError) and exc.fields:
            response["fields"] = exc.fields
        if isinstance(exc, ProviderResponseError) and exc.private_output is not None:
            # Same private parent/child pipe as valid content. Never log this or
            # expose it in public errors; acceptance recorders may retain it.
            response["private_output"] = exc.private_output
    except httpx.TimeoutException:
        response = {"ok": False, "code": "provider_timeout", "uncertain": True}
    except httpx.HTTPError:
        response = {"ok": False, "code": "provider_unavailable", "uncertain": True}
    except (ValueError, TypeError, json.JSONDecodeError):
        response = {"ok": False, "code": "invalid_provider_response", "uncertain": True}
    except Exception:
        response = {"ok": False, "code": "provider_unavailable", "uncertain": True}
    # Invalid diagnostic surrogates use JSON escapes; valid text stays UTF-8.
    serialized = json.dumps(response, ensure_ascii=False, separators=(",", ":"))
    sys.stdout.write((serialized + "\n").encode("utf-8", errors="backslashreplace").decode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
