"""Run a fixed provider operation with only its required credential."""
import json
import os
import subprocess
import sys


class ProviderFailure(RuntimeError):
    def __init__(self, code, uncertain=False, *, fields=None, private_output=None):
        self.code, self.uncertain = code, uncertain
        self.fields, self.private_output = fields or [], private_output
        super().__init__(code)


class Gateway:
    def invoke(self, message, *, on_preview=None):
        provider = message.get("provider")
        variable = {"siliconflow": "SILICONFLOW_API_KEY", "mureka": "MUREKA_API_KEY"}.get(provider)
        if not variable:
            raise ProviderFailure("unsupported_provider")
        key = os.environ.get(variable)
        if not key:
            raise ProviderFailure("provider_not_configured")
        env = {name: os.environ[name] for name in ("PATH", "SSL_CERT_FILE", "SSL_CERT_DIR") if name in os.environ}
        env.update({variable: key, "PYTHONIOENCODING": "utf-8"})
        message = {**message, **({"stream_preview": True} if on_preview is not None else {})}
        try:
            result = subprocess.run(
                [sys.executable, "-m", "story_to_song.engine.model_runtime"],
                input=json.dumps(message, ensure_ascii=False), text=True, encoding="utf-8",
                capture_output=True, timeout=370 if provider == "siliconflow" else 55, env=env,
            )
            if result.returncode or len(result.stdout) > 512_000:
                raise ProviderFailure("invalid_provider_response", uncertain=True)
            lines = result.stdout.splitlines()
            value = json.loads(lines[-1])
            if on_preview is not None:
                for line in lines[:-1]:
                    update = json.loads(line)
                    if "preview" in update:
                        on_preview(update["preview"])
        except (subprocess.TimeoutExpired, OSError, UnicodeError, ValueError) as exc:
            raise ProviderFailure("provider_transport_unknown", uncertain=True) from exc
        if value.get("ok") is not True:
            raise ProviderFailure(value.get("code", "provider_failed"), value.get("uncertain", True),
                                  fields=value.get("fields"), private_output=value.get("private_output"))
        if not isinstance(value.get("result"), dict):
            raise ProviderFailure("invalid_provider_response", uncertain=True)
        return value["result"]
