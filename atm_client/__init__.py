"""Standalone sync TCP ATM client package.

Run many processes/threads against ``atm_monitoring.server``:

    python -m atm_client --atm-id DSP-01 --type dispenser
    python -m atm_client.runner --count 5 --type mixed
"""

from atm_client.agent import AtmAgent
from atm_client.config import ClientConfig

__version__ = "0.1.0"
__all__ = ["AtmAgent", "ClientConfig", "__version__"]
