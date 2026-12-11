"""The first session load creates the shared global file; other events do not."""
import pytest

from chef.infrastructure import user_config
from chef.runtimes import session as session_rules

SUBAGENT = {"hook_event_name": "SubagentStart", "agent_id": "a1"}

