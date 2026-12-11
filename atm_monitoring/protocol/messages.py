from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Any


class MsgType(IntEnum):
    # Session / monitoring registration
    LOGIN = 1
    LOGIN_ACK = 2
    LOGIN_NAK = 3
    HEARTBEAT = 4
    HEARTBEAT_ACK = 5
    LOGOUT = 6

    # Cash operations
    DISPENSE_REQ = 10
    DISPENSE_ACK = 11
    DISPENSE_NAK = 12
    WITHDRAW_REQ = 20
    WITHDRAW_ACK = 21
    WITHDRAW_NAK = 22

    # Electronic journal (chunked)
    EJ_BEGIN = 30
    EJ_CHUNK = 31
    EJ_COMMIT = 32
    EJ_ACK = 33
    EJ_NAK = 34

    # Monitoring status / alerts
    STATUS_REQ = 40
    STATUS_RSP = 41
    ALERT = 42
    ALERT_ACK = 43

    # Application / diagnostic log upload
    LOG_BEGIN = 50
    LOG_CHUNK = 51
    LOG_COMMIT = 52
    LOG_ACK = 53
    LOG_NAK = 54

    # Admin operations (ATM reports completion / requests server-side action)
    ADMIN_REQ = 60
    ADMIN_ACK = 61
    ADMIN_NAK = 62

    # Fraudulent activity reporting
    FRAUD_REPORT = 70
    FRAUD_ACK = 71
    FRAUD_NAK = 72


@dataclass
class Login:
    atm_id: str
    atm_type: int
    resume_seq: int = 0
    cassette_slots: int = 4


@dataclass
class LoginAck:
    session_id: str
    next_seq: int
    server_time: int


@dataclass
class LoginNak:
    reason_code: int
    reason: str


@dataclass
class Heartbeat:
    seq: int
    uptime_sec: int = 0
    cpu_load_pct: int = 0


@dataclass
class HeartbeatAck:
    seq: int
    server_time: int = 0


@dataclass
class Logout:
    reason_code: int = 0


@dataclass
class DispenseReq:
    req_id: str
    amounts: tuple[int, ...]
    seq: int


@dataclass
class DispenseAck:
    req_id: str
    seq: int
    remaining: tuple[int, ...]


@dataclass
class DispenseNak:
    req_id: str
    seq: int
    reason_code: int
    reason: str


@dataclass
class WithdrawReq:
    req_id: str
    card_pan_last4: str
    amount_cents: int
    seq: int


@dataclass
class WithdrawAck:
    req_id: str
    seq: int
    auth_code: str
    dispense_plan: tuple[int, ...]


@dataclass
class WithdrawNak:
    req_id: str
    seq: int
    reason_code: int
    reason: str


@dataclass
class EjBegin:
    upload_id: str
    total_chunks: int
    total_bytes: int
    content_sha256: str
    filename: str = "ej.bin"


@dataclass
class EjChunk:
    upload_id: str
    chunk_index: int
    data: bytes


@dataclass
class EjCommit:
    upload_id: str


@dataclass
class EjAck:
    upload_id: str
    status: str


@dataclass
class EjNak:
    upload_id: str
    reason_code: int
    reason: str


@dataclass
class StatusReq:
    seq: int = 0
    detail_level: int = 0  # 0=basic 1=full


@dataclass
class StatusRsp:
    atm_id: str
    atm_type: int
    cassette: tuple[int, ...]
    online: bool
    seq: int
    mode: int = 0
    locked: bool = False
    alert_count: int = 0
    fraud_count: int = 0
    ej_uploads: int = 0
    log_uploads: int = 0


@dataclass
class Alert:
    atm_id: str
    code: int
    message: str
    seq: int = 0


@dataclass
class AlertAck:
    seq: int


@dataclass
class LogBegin:
    upload_id: str
    log_name: str
    total_chunks: int
    total_bytes: int
    content_sha256: str
    severity: int = 0  # 0=info 1=warn 2=error


@dataclass
class LogChunk:
    upload_id: str
    chunk_index: int
    data: bytes


@dataclass
class LogCommit:
    upload_id: str


@dataclass
class LogAck:
    upload_id: str
    status: str


@dataclass
class LogNak:
    upload_id: str
    reason_code: int
    reason: str


@dataclass
class AdminReq:
    req_id: str
    opcode: int
    seq: int
    payload: str = ""


@dataclass
class AdminAck:
    req_id: str
    opcode: int
    seq: int
    result: str = "ok"


@dataclass
class AdminNak:
    req_id: str
    opcode: int
    seq: int
    reason_code: int
    reason: str


@dataclass
class FraudReport:
    report_id: str
    category: int
    severity: int
    detail: str
    seq: int
    related_pan_last4: str = ""
    evidence_ref: str = ""


@dataclass
class FraudAck:
    report_id: str
    seq: int
    case_id: str
    action: str  # logged | escalated | lock_recommended


@dataclass
class FraudNak:
    report_id: str
    seq: int
    reason_code: int
    reason: str


Message = (
    Login
    | LoginAck
    | LoginNak
    | Heartbeat
    | HeartbeatAck
    | Logout
    | DispenseReq
    | DispenseAck
    | DispenseNak
    | WithdrawReq
    | WithdrawAck
    | WithdrawNak
    | EjBegin
    | EjChunk
    | EjCommit
    | EjAck
    | EjNak
    | StatusReq
    | StatusRsp
    | Alert
    | AlertAck
    | LogBegin
    | LogChunk
    | LogCommit
    | LogAck
    | LogNak
    | AdminReq
    | AdminAck
    | AdminNak
    | FraudReport
    | FraudAck
    | FraudNak
)


_TYPE_MAP: dict[type, MsgType] = {
    Login: MsgType.LOGIN,
    LoginAck: MsgType.LOGIN_ACK,
    LoginNak: MsgType.LOGIN_NAK,
    Heartbeat: MsgType.HEARTBEAT,
    HeartbeatAck: MsgType.HEARTBEAT_ACK,
    Logout: MsgType.LOGOUT,
    DispenseReq: MsgType.DISPENSE_REQ,
    DispenseAck: MsgType.DISPENSE_ACK,
    DispenseNak: MsgType.DISPENSE_NAK,
    WithdrawReq: MsgType.WITHDRAW_REQ,
    WithdrawAck: MsgType.WITHDRAW_ACK,
    WithdrawNak: MsgType.WITHDRAW_NAK,
    EjBegin: MsgType.EJ_BEGIN,
    EjChunk: MsgType.EJ_CHUNK,
    EjCommit: MsgType.EJ_COMMIT,
    EjAck: MsgType.EJ_ACK,
    EjNak: MsgType.EJ_NAK,
    StatusReq: MsgType.STATUS_REQ,
    StatusRsp: MsgType.STATUS_RSP,
    Alert: MsgType.ALERT,
    AlertAck: MsgType.ALERT_ACK,
    LogBegin: MsgType.LOG_BEGIN,
    LogChunk: MsgType.LOG_CHUNK,
    LogCommit: MsgType.LOG_COMMIT,
    LogAck: MsgType.LOG_ACK,
    LogNak: MsgType.LOG_NAK,
    AdminReq: MsgType.ADMIN_REQ,
    AdminAck: MsgType.ADMIN_ACK,
    AdminNak: MsgType.ADMIN_NAK,
    FraudReport: MsgType.FRAUD_REPORT,
    FraudAck: MsgType.FRAUD_ACK,
    FraudNak: MsgType.FRAUD_NAK,
}


def message_type_of(msg: Message) -> MsgType:
    return _TYPE_MAP[type(msg)]


def as_dict(msg: Message) -> dict[str, Any]:
    data = msg.__dict__.copy()
    for key, value in list(data.items()):
        if isinstance(value, tuple):
            data[key] = list(value)
        elif isinstance(value, bytes):
            data[key] = value.hex()
    data["_type"] = message_type_of(msg).name
    return data
