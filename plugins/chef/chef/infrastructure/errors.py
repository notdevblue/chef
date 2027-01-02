"""infrastructure / errors."""


class UsageError(Exception):
    def __init__(self, message, *, code=None):
        super().__init__(message)
        if code:
            self.code = code
