from __future__ import annotations

from dataclasses import dataclass, field

from atm_monitoring.types import DEFAULT_EJ_PORTS, DEFAULT_PORTS, AtmType, parse_atm_type


@dataclass
class ClientConfig:
    """Connection and behavioral settings for one ATM client process."""

    atm_id: str
    atm_type: AtmType
    host: str = "127.0.0.1"
    port: int | None = None
    ej_port: int | None = None
    cassette_slots: int = 4
    connect_timeout: float = 10.0
    read_timeout: float = 60.0
    heartbeat_interval: float = 5.0
    status_interval: float = 15.0
    chunk_size: int = 1024
    auto_ej_channel: bool = True
    tags: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if isinstance(self.atm_type, str):
            self.atm_type = parse_atm_type(self.atm_type)
        if self.port is None:
            self.port = DEFAULT_PORTS[self.atm_type]
        if self.ej_port is None:
            self.ej_port = DEFAULT_EJ_PORTS.get(self.atm_type)
        if self.atm_type.name == "DISPENSER" and self.cassette_slots not in (2, 4):
            self.cassette_slots = 2

    @property
    def primary_endpoint(self) -> tuple[str, int]:
        assert self.port is not None
        return self.host, self.port

    @property
    def ej_endpoint(self) -> tuple[str, int] | None:
        if self.ej_port is None:
            return None
        return self.host, self.ej_port

    def to_dict(self) -> dict:
        return {
            "atm_id": self.atm_id,
            "atm_type": self.atm_type.name.lower(),
            "host": self.host,
            "port": self.port,
            "ej_port": self.ej_port,
            "cassette_slots": self.cassette_slots,
            "heartbeat_interval": self.heartbeat_interval,
            "status_interval": self.status_interval,
            "chunk_size": self.chunk_size,
            "tags": dict(self.tags),
        }
