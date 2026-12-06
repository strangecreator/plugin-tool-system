"""Bounded HTTP transport shared by model and public-data adapters."""

import json
import time
import logging
from typing import Any

import httpx

from plugin_tool_system.errors import AppError

logger = logging.getLogger(__name__)
MAX_RESPONSE_BYTES = 2_000_000
RETRY_STATUSES = {429, 500, 502, 503, 504}


class JSONHTTP:
    def __init__(self, client: httpx.Client, retries: int = 2) -> None:
        self.client = client
        self.retries = retries

    def request(self, method: str, url: str, **kwargs: Any) -> Any:
        for attempt in range(self.retries + 1):
            try:
                with self.client.stream(method, url, **kwargs) as response:
                    if response.status_code in RETRY_STATUSES and attempt < self.retries:
                        logger.warning("http_retry", extra={"fields": {"attempt": attempt + 1, "status": response.status_code}})
                        time.sleep(min(0.25 * 2**attempt, 2))
                        continue

                    if response.is_error or response.is_redirect:
                        raise AppError("http_status", f"The service returned HTTP {response.status_code}.")

                    chunks = bytearray()
                    for chunk in response.iter_bytes():
                        chunks.extend(chunk)
                        if len(chunks) > MAX_RESPONSE_BYTES:
                            raise AppError("response_too_large", "The service response exceeded the 2 MB limit.")

                    try:
                        return json.loads(chunks)
                    except (ValueError, UnicodeError) as exc:
                        raise AppError("invalid_json", "The service returned invalid JSON.") from exc

            except httpx.TransportError as exc:
                if attempt == self.retries:
                    raise AppError("http_connection", "The service could not be reached within the configured timeout.") from exc

                logger.warning("http_retry", extra={"fields": {"attempt": attempt + 1, "reason": "connection"}})
                time.sleep(min(0.25 * 2**attempt, 2))

        raise AssertionError("Retry loop must return or raise.")
