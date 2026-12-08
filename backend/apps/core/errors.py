class ApiError(Exception):
    """Raised anywhere in the API; rendered as {"code", "message", "details"}."""

    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        self.status, self.code, self.message, self.details = status, code, message, details or {}
        super().__init__(message)
