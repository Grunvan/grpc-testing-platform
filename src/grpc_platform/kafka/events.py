import json
import uuid
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

PaymentEventType = Literal["payment.created", "payment.completed", "payment.failed"]


class PaymentEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    event_type: PaymentEventType
    payment_id: str
    from_account_id: str
    to_account_id: str
    amount_minor: int
    currency: str
    status: str
    failure_reason: str = ""
    occurred_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    schema_version: int = 1

    def to_json_bytes(self) -> bytes:
        return self.model_dump_json().encode("utf-8")

    @classmethod
    def from_json_bytes(cls, raw: bytes) -> "PaymentEvent":
        data = json.loads(raw.decode("utf-8"))
        return cls.model_validate(data)
