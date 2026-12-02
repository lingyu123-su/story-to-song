"""Text accepted by UTF-8 transport and PostgreSQL text/JSONB storage."""


def require_json_text(data):
    pending = [data]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            pending.extend(value)
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, str):
            if "\x00" in value:
                raise ValueError("NUL is not supported by PostgreSQL text")
            value.encode("utf-8")
