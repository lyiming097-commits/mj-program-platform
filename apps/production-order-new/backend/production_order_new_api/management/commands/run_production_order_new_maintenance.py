"""Maintenance command for the standalone production-order-new app.

The implementation lives in the legacy-named module for compatibility with
existing local invocations; the new app manifest uses this explicit command
name so it cannot accidentally target the old application.
"""

from .run_production_order_maintenance import Command

__all__ = ["Command"]
