"""Effective and actual operator identities used by warehouse commands."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Actor:
    user_id: str
    name: str
    actor_user_id: str
    actor_name: str
    request_id: str = ""

    def audit_fields(self):
        return {"effective_user_id": self.user_id, "effective_user_name": self.name,
                "actor_user_id": self.actor_user_id, "actor_name": self.actor_name}
