import uuid
from dataclasses import dataclass

from faker import Faker

_faker = Faker()


@dataclass(frozen=True)
class AccountPayload:
    email: str
    full_name: str
    initial_balance_minor: int
    currency: str


def build_account_payload(
    *,
    email: str | None = None,
    full_name: str | None = None,
    initial_balance_minor: int = 100_000,
    currency: str = "RUB",
) -> AccountPayload:
    suffix = uuid.uuid4().hex[:8]
    return AccountPayload(
        email=email if email is not None else f"user-{suffix}@example.test",
        full_name=full_name if full_name is not None else _faker.name(),
        initial_balance_minor=initial_balance_minor,
        currency=currency,
    )
