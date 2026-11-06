"""TeaVPN local preparation station. No remote shell or automatic flash driver."""
VERSION = "0.1.0"


class StationError(Exception):
    """A fixed public error code, never a command output or remote response."""

    def __init__(self, code, http_status=0):
        self.code = code
        self.http_status = http_status
        super().__init__(code)
