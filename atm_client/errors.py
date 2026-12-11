from __future__ import annotations


class ClientError(Exception):
    """Base client error."""


class LoginError(ClientError):
    def __init__(self, reason_code: int, reason: str) -> None:
        super().__init__(f"login failed ({reason_code}): {reason}")
        self.reason_code = reason_code
        self.reason = reason


class OperationError(ClientError):
    def __init__(self, op: str, reason: str, reason_code: int = 0) -> None:
        super().__init__(f"{op} failed: {reason}")
        self.op = op
        self.reason = reason
        self.reason_code = reason_code


class NotConnectedError(ClientError):
    pass
