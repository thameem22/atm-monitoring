"""Shared protocol limits and reason codes."""

from __future__ import annotations

MAX_FRAME_BODY = 1_000_000
MAX_CHUNK_BYTES = 60_000
MAX_STRING = 64
MAX_REASON = 120
MAX_LOG_NAME = 96
MAX_ADMIN_PAYLOAD = 256
MAX_FRAUD_DETAIL = 200

# Login / session
REASON_FRAMING = 400
REASON_NOT_LOGGED_IN = 401
REASON_WRONG_PORT = 403
REASON_NOT_FOUND = 404
REASON_CONFLICT = 409
REASON_VALIDATION = 422

# Admin opcodes (client -> server)
ADMIN_LOCK = 1
ADMIN_UNLOCK = 2
ADMIN_RELOAD_CASSETTE = 3
ADMIN_SET_MODE = 4
ADMIN_CLEAR_ALERTS = 5
ADMIN_FORCE_STATUS = 6
ADMIN_REBOOT_SOFT = 7

ADMIN_OPCODE_NAMES = {
    ADMIN_LOCK: "lock",
    ADMIN_UNLOCK: "unlock",
    ADMIN_RELOAD_CASSETTE: "reload_cassette",
    ADMIN_SET_MODE: "set_mode",
    ADMIN_CLEAR_ALERTS: "clear_alerts",
    ADMIN_FORCE_STATUS: "force_status",
    ADMIN_REBOOT_SOFT: "reboot_soft",
}

# Fraud categories
FRAUD_CARD_SKIM = 1
FRAUD_PIN_CAPTURE = 2
FRAUD_CASH_TRAP = 3
FRAUD_MULTIPLE_DENIED = 4
FRAUD_GEOFENCE = 5
FRAUD_TAMPER = 6
FRAUD_SUSPICIOUS_PATTERN = 7

FRAUD_CATEGORY_NAMES = {
    FRAUD_CARD_SKIM: "card_skim",
    FRAUD_PIN_CAPTURE: "pin_capture",
    FRAUD_CASH_TRAP: "cash_trap",
    FRAUD_MULTIPLE_DENIED: "multiple_denied",
    FRAUD_GEOFENCE: "geofence",
    FRAUD_TAMPER: "tamper",
    FRAUD_SUSPICIOUS_PATTERN: "suspicious_pattern",
}

# Operating modes stored on monitor
MODE_NORMAL = 0
MODE_OUT_OF_SERVICE = 1
MODE_MAINTENANCE = 2
MODE_FRAUD_LOCK = 3

MODE_NAMES = {
    MODE_NORMAL: "normal",
    MODE_OUT_OF_SERVICE: "out_of_service",
    MODE_MAINTENANCE: "maintenance",
    MODE_FRAUD_LOCK: "fraud_lock",
}
