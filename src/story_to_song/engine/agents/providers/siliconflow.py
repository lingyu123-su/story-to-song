"""Trusted SiliconFlow configuration for the isolated framework client."""

API_BASE_URL = "https://api.siliconflow.cn/v1"
MODEL_ID = "deepseek-ai/DeepSeek-V4-Flash"
MATERIAL_MODEL_ID = "zai-org/GLM-5.3"
KOREAN_REVIEW_MODEL_ID = "zai-org/GLM-5.3"
REVIEW_MODEL_IDS = (MODEL_ID, KOREAN_REVIEW_MODEL_ID)
HTTP_TIMEOUT_SECONDS = 360


def validate_review_model(value: str) -> str:
    if not isinstance(value, str) or value not in REVIEW_MODEL_IDS:
        raise ValueError("invalid_review_model")
    return value


class ProviderResponseError(Exception):
    def __init__(self, code: str, uncertain: bool = False, fields: list[str] | None = None,
                 private_output: str | None = None):
        self.code = code
        self.uncertain = uncertain
        self.fields = fields or []
        self.private_output = private_output[:64_000] if private_output is not None else None
        super().__init__(code)
