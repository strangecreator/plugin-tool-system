"""Errors safe to return to a model or display in a trace."""


class AppError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


class ToolError(AppError):
    """An expected tool failure that the model can recover from."""
