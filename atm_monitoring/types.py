from __future__ import annotations

from enum import IntEnum


class AtmType(IntEnum):
    """Hardware profile. Each type binds to its own TCP listener by default."""

    DISPENSER = 1  # cash-out only (no card withdrawal auth flow)
    WITHDRAWAL_DISPENSER = 2  # full ATM: card withdraw + dispense
    DESKTOP = 3  # teller/desktop ATM; longer sessions, EJ on side channel


ATM_TYPE_NAMES = {
    AtmType.DISPENSER: "dispenser",
    AtmType.WITHDRAWAL_DISPENSER: "withdrawal_dispenser",
    AtmType.DESKTOP: "desktop",
}


def parse_atm_type(value: str | int) -> AtmType:
    if isinstance(value, AtmType):
        return value
    if isinstance(value, int):
        return AtmType(value)
    key = str(value).strip().lower().replace("-", "_")
    for enum_val, name in ATM_TYPE_NAMES.items():
        if key == name or key == str(int(enum_val)):
            return enum_val
    raise ValueError(f"Unknown ATM type: {value!r}")


class CassetteLayout(IntEnum):
    NOTES_2 = 2
    NOTES_4 = 4


# Default TCP ports — one listener per ATM type (different connection endpoints).
DEFAULT_PORTS: dict[AtmType, int] = {
    AtmType.DISPENSER: 9101,
    AtmType.WITHDRAWAL_DISPENSER: 9102,
    AtmType.DESKTOP: 9103,
}

# Optional second channel for EJ / journal upload (desktop + full ATM).
DEFAULT_EJ_PORTS: dict[AtmType, int | None] = {
    AtmType.DISPENSER: None,
    AtmType.WITHDRAWAL_DISPENSER: 9202,
    AtmType.DESKTOP: 9203,
}
