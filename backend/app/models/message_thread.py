"""Message thread model - imported from message.py for schema references.

This file exists to satisfy the import in schemas/message.py.
The actual models are defined in app/models/message.py to keep them together.
"""
# Re-export from message.py for clean imports
from app.models.message import (
    Message,
    MessageDirection,
    MessageStatus,
    MessageType,
    MessageThread,
    ThreadChannel,
    ThreadStatus,
)

__all__ = [
    "MessageThread",
    "ThreadChannel",
    "ThreadStatus",
    "Message",
    "MessageDirection",
    "MessageStatus",
    "MessageType",
]