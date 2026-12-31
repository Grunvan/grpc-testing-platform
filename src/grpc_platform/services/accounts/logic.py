import re
import uuid
from datetime import UTC, datetime

from grpc_platform.errors import (
    ConflictError,
    NotFoundError,
    PreconditionFailedError,
    ValidationError,
)
from grpc_platform.services.accounts.repository import AccountRecord, AccountRepository

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SUPPORTED_CURRENCIES = {"RUB", "USD", "EUR"}
VALID_STATUSES = {"ACTIVE", "FROZEN"}
MAX_BALANCE_MINOR = 10_000_000_000_00


class AccountsLogic:
    def __init__(self, repo: AccountRepository) -> None:
        self._repo = repo

    def create_account(
        self,
        email: str,
        full_name: str,
        initial_balance_minor: int,
        currency: str,
    ) -> AccountRecord:
        normalized_email = email.strip().lower()
        cleaned_name = full_name.strip()

        if not EMAIL_RE.match(normalized_email):
            raise ValidationError("invalid email format")
        if not cleaned_name or len(cleaned_name) > 200:
            raise ValidationError("full_name must be between 1 and 200 characters")
        if currency not in SUPPORTED_CURRENCIES:
            raise ValidationError(f"unsupported currency: {currency}")
        if initial_balance_minor < 0:
            raise ValidationError("initial balance cannot be negative")
        if initial_balance_minor > MAX_BALANCE_MINOR:
            raise ValidationError("initial balance exceeds platform limit")

        if self._repo.get_by_email(normalized_email) is not None:
            raise ConflictError(f"account with email {normalized_email} already exists")

        record = AccountRecord(
            id=str(uuid.uuid4()),
            email=normalized_email,
            full_name=cleaned_name,
            balance_minor=initial_balance_minor,
            currency=currency,
            status="ACTIVE",
            created_at=datetime.now(UTC),
        )
        return self._repo.create(record)

    def get_account(self, account_id: str) -> AccountRecord:
        if not account_id or not account_id.strip():
            raise ValidationError("account_id is required")
        account = self._repo.get(account_id.strip())
        if account is None:
            raise NotFoundError(f"account {account_id} not found")
        return account

    def list_accounts(
        self,
        limit: int = 20,
        offset: int = 0,
        currency: str | None = None,
    ) -> tuple[list[AccountRecord], int]:
        if limit <= 0:
            limit = 20
        if limit > 100:
            raise ValidationError("limit cannot exceed 100")
        if offset < 0:
            raise ValidationError("offset cannot be negative")
        if currency is not None and currency not in SUPPORTED_CURRENCIES:
            raise ValidationError(f"unsupported currency filter: {currency}")
        return self._repo.list(limit=limit, offset=offset, currency=currency)

    def adjust_balance(
        self,
        account_id: str,
        delta_minor: int,
        currency: str,
    ) -> AccountRecord:
        if delta_minor == 0:
            raise ValidationError("delta_minor cannot be zero")
        if currency not in SUPPORTED_CURRENCIES:
            raise ValidationError(f"unsupported currency: {currency}")

        account = self.get_account(account_id)
        if account.status != "ACTIVE":
            raise PreconditionFailedError(f"account {account_id} is {account.status}")
        if account.currency != currency:
            raise PreconditionFailedError(
                f"currency mismatch: account uses {account.currency}, got {currency}"
            )

        new_balance = account.balance_minor + delta_minor
        if new_balance < 0:
            raise PreconditionFailedError("insufficient funds")
        if new_balance > MAX_BALANCE_MINOR:
            raise ValidationError("resulting balance exceeds platform limit")

        return self._repo.update_balance(account.id, new_balance)

    def update_status(self, account_id: str, status: str) -> AccountRecord:
        if status not in VALID_STATUSES:
            raise ValidationError(f"unsupported account status: {status}")
        account = self.get_account(account_id)
        return self._repo.update_status(account.id, status)
