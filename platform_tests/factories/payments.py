import uuid
from dataclasses import dataclass

from faker import Faker

_faker = Faker()


@dataclass(frozen=True)
class PaymentPayload:
    from_account_id: str
    to_account_id: str
    amount_minor: int
    currency: str
    idempotency_key: str
    description: str


def build_payment_payload(
    from_account_id: str,
    to_account_id: str,
    *,
    amount_minor: int = 10_000,
    currency: str = "RUB",
    idempotency_key: str | None = None,
    description: str | None = None,
) -> PaymentPayload:
    return PaymentPayload(
        from_account_id=from_account_id,
        to_account_id=to_account_id,
        amount_minor=amount_minor,
        currency=currency,
        idempotency_key=idempotency_key
        if idempotency_key is not None
        else f"idem-{uuid.uuid4().hex}",
        description=description if description is not None else _faker.sentence(nb_words=4),
    )
