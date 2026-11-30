"""Public contract for delivering Outbound Messages.

Only the names in ``__all__`` may be used outside this feature.
"""

from __future__ import annotations

from qotd.usecases.outbound._deliver import (
    deliver_outbound_message,
)

__all__ = [
    "deliver_outbound_message",
]
