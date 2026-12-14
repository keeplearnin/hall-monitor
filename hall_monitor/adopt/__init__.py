"""Put an existing agent under hall-monitor governance (adoption interface, pre-stable 0.x).

    from hall_monitor.adopt import Agent, Governance, Refused

    gov = Governance.open("hall-monitor.yaml")
    summary = gov.run(AGENT, scope="ticket-1042", input=text, carries=[])

The public names are the ones in __all__, documented in docs/adoption/api.md. That page is the
contract the shared core implements (roadmap release R4), so code written against it shouldn't
change when the core lands. Everything else in hall_monitor is internal and may change without
notice, except the command lines the API page lists.
"""

from hall_monitor.adopt.config import AdoptConfig, load_config
from hall_monitor.adopt.core import (
    Agent,
    AuditCheck,
    Governance,
    Refused,
    ScriptedProvider,
    StopNotLoggedError,
)
from hall_monitor.agents.base import escape

API_VERSION = "0.1"

__all__ = [
    "API_VERSION",
    "AdoptConfig",
    "Agent",
    "AuditCheck",
    "Governance",
    "Refused",
    "ScriptedProvider",
    "StopNotLoggedError",
    "escape",
    "load_config",
]
