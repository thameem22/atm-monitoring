"""Transport and protocol errors for sync TCP."""


class ProtocolError(Exception):
    """Malformed frame or illegal message for the current session state."""


class ConnectionClosed(Exception):
    """Peer closed the TCP connection or read returned empty."""


class TimeoutError(ProtocolError):
    """Socket operation timed out."""
