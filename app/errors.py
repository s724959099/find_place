class UpstreamError(Exception):
    """An external service (OpenRouter, Google) failed; distinct from "nothing found"."""

    def __init__(self, service: str, status: int | None = None) -> None:
        self.service = service
        self.status = status
        super().__init__(f"{service} request failed" + (f" (HTTP {status})" if status else ""))
