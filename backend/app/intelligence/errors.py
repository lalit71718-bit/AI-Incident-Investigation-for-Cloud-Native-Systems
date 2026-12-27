class RunError(Exception):
    """A telemetry run that cannot start or finish. The text is for the person, and never holds telemetry."""

    def __init__(self, status: int, code: str, message: str, **extra):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra
