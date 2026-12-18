"""Business Logic calculations adapted from the Stage 3B implementation.

The package deliberately does not alter MQTT ingestion, public API routes, or
the persistence implementations.  ``BusinessLogicAdapter`` is the only
adapter-facing entry point.
"""

from app.analytics.business.adapter import BusinessLogicAdapter

__all__ = ["BusinessLogicAdapter"]
