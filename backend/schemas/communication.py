"""Communication and booking schemas."""

from pydantic import BaseModel


class OutboundPreview(BaseModel):
    message_type: str
    template_id: str
    content: str
    channel: str
    blocked_reason: str | None = None
