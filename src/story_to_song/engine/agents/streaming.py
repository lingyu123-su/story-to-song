"""Track SSE termination without retaining reasoning, headers or raw frames."""

import httpx2

MAX_JSON_WHITESPACE_RUN = 2048


class StreamEnd:
    def __init__(self):
        self.done = False
        self.invalid = False
        self.pending = b""

    def feed(self, data):
        self.pending += data
        while b"\n" in self.pending:
            line, self.pending = self.pending.split(b"\n", 1)
            if line.startswith(b"data:") and line[5:].strip() == b"[DONE]":
                self.done = True
        if len(self.pending) > 64_000:
            self.invalid = True
            self.pending = b""


class TrackedStream(httpx2.AsyncByteStream):
    def __init__(self, source, end):
        self.source, self.end = source, end

    async def __aiter__(self):
        async for data in self.source:
            self.end.feed(data)
            yield data

    async def aclose(self):
        await self.source.aclose()


class JsonRootEnd:
    """Locate a closed root or stalled whitespace, without accepting partial JSON."""

    def __init__(self):
        self.offset = 0
        self.depth = 0
        self.quoted = False
        self.escaped = False
        self.started = False
        self.finished = False
        self.whitespace_run = 0
        self.stalled = False

    def feed(self, text):
        if self.finished or self.stalled:
            return None
        for char in text:
            self.offset += 1
            # Bound non-content output without limiting whitespace in lyrics.
            if self.started and not self.quoted and char in " \t\r\n":
                self.whitespace_run += 1
                if self.whitespace_run > MAX_JSON_WHITESPACE_RUN:
                    self.stalled = True
                    return None
            else:
                self.whitespace_run = 0
            if not self.started:
                if char.isspace():
                    continue
                if char != "{":
                    self.finished = True
                    return None
                self.started = True
                self.depth = 1
            elif self.quoted:
                if self.escaped:
                    self.escaped = False
                elif char == "\\":
                    self.escaped = True
                elif char == '"':
                    self.quoted = False
            elif char == '"':
                self.quoted = True
            elif char in "{[":
                self.depth += 1
            elif char in "}]":
                self.depth -= 1
                if self.depth == 0:
                    self.finished = True
                    return self.offset
        return None
