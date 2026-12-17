"""One error type for the API. Services raise it; main.py turns it into JSON."""

from __future__ import annotations


class ApiError(Exception):
    def __init__(self, status_code: int, body: dict):
        super().__init__(body.get("message", ""))
        self.status_code = status_code
        self.body = body
