from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from atm_client.connection import SyncConnection

logger = logging.getLogger(__name__)


class OpsBase:
    def __init__(self, conn: SyncConnection) -> None:
        self.conn = conn

    @property
    def atm_id(self) -> str:
        return self.conn.config.atm_id

    @property
    def atm_type(self):
        return self.conn.config.atm_type
