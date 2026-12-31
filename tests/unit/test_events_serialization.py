import json

import pytest
from pydantic import ValidationError as PydanticValidationError

from grpc_platform.kafka.events import PaymentEvent


@pytest.mark.smoke
@pytest.mark.parametrize(
    "event_type",
    ["payment.created", "payment.completed", "payment.failed"],
)
def test_payment_event_roundtrip_json(event_type: str) -> None:
    evt = PaymentEvent(
        event_type=event_type,  # type: ignore[arg-type]
        payment_id="pay-123",
        from_account_id="acc-a",
        to_account_id="acc-b",
        amount_minor=999_99,
        currency="RUB",
        status="COMPLETED",
        failure_reason="",
    )
    raw = evt.to_json_bytes()
    parsed = PaymentEvent.from_json_bytes(raw)
    assert parsed == evt
    assert parsed.schema_version == 1


@pytest.mark.regression
def test_payment_event_rejects_unknown_event_type() -> None:
    bad_payload = json.dumps(
        {
            "event_type": "payment.unknown",
            "payment_id": "p1",
            "from_account_id": "a1",
            "to_account_id": "a2",
            "amount_minor": 100,
            "currency": "RUB",
            "status": "PENDING",
        }
    ).encode("utf-8")
    with pytest.raises(PydanticValidationError):
        PaymentEvent.from_json_bytes(bad_payload)


@pytest.mark.regression
def test_payment_event_rejects_missing_required_fields() -> None:
    with pytest.raises(PydanticValidationError):
        PaymentEvent.from_json_bytes(b'{"event_type": "payment.created"}')


@pytest.mark.regression
def test_payment_event_rejects_malformed_json() -> None:
    with pytest.raises(json.JSONDecodeError):
        PaymentEvent.from_json_bytes(b"{not-json")
