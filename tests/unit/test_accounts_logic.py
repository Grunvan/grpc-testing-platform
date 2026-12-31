import pytest

from grpc_platform.errors import (
    ConflictError,
    NotFoundError,
    PreconditionFailedError,
    ValidationError,
)
from grpc_platform.services.accounts.logic import MAX_BALANCE_MINOR, AccountsLogic


@pytest.mark.smoke
def test_create_account_normalizes_email_and_sets_active(accounts_logic: AccountsLogic) -> None:
    acc = accounts_logic.create_account("  Alice@Example.COM ", " Alice Smith ", 50_000, "RUB")
    assert acc.email == "alice@example.com"
    assert acc.full_name == "Alice Smith"
    assert acc.balance_minor == 50_000
    assert acc.currency == "RUB"
    assert acc.status == "ACTIVE"


@pytest.mark.regression
@pytest.mark.parametrize("currency", ["RUB", "USD", "EUR"])
def test_create_account_supported_currencies(accounts_logic: AccountsLogic, currency: str) -> None:
    acc = accounts_logic.create_account(f"user-{currency}@test.dev", "Tester", 0, currency)
    assert acc.currency == currency
    assert acc.balance_minor == 0


@pytest.mark.regression
@pytest.mark.parametrize(
    "bad_email",
    ["", "   ", "plain", "no-domain@", "@no-local.com", "a@b", "has space@test.com"],
)
def test_create_account_rejects_invalid_email(
    accounts_logic: AccountsLogic, bad_email: str
) -> None:
    with pytest.raises(ValidationError, match="email"):
        accounts_logic.create_account(bad_email, "User", 100, "RUB")


@pytest.mark.regression
@pytest.mark.parametrize("bad_name", ["", "   ", "x" * 201])
def test_create_account_rejects_invalid_name(accounts_logic: AccountsLogic, bad_name: str) -> None:
    with pytest.raises(ValidationError, match="full_name"):
        accounts_logic.create_account("valid@test.dev", bad_name, 100, "RUB")


@pytest.mark.regression
@pytest.mark.parametrize("bad_currency", ["", "GBP", "BTC", "rub"])
def test_create_account_rejects_unsupported_currency(
    accounts_logic: AccountsLogic, bad_currency: str
) -> None:
    with pytest.raises(ValidationError, match="currency"):
        accounts_logic.create_account("valid@test.dev", "User", 100, bad_currency)


@pytest.mark.regression
def test_create_account_rejects_negative_balance(accounts_logic: AccountsLogic) -> None:
    with pytest.raises(ValidationError, match="negative"):
        accounts_logic.create_account("neg@test.dev", "User", -1, "RUB")


@pytest.mark.regression
def test_create_account_rejects_balance_over_limit(accounts_logic: AccountsLogic) -> None:
    with pytest.raises(ValidationError, match="limit"):
        accounts_logic.create_account("big@test.dev", "User", MAX_BALANCE_MINOR + 1, "RUB")


@pytest.mark.regression
def test_create_account_accepts_exact_max_balance(accounts_logic: AccountsLogic) -> None:
    acc = accounts_logic.create_account("max@test.dev", "User", MAX_BALANCE_MINOR, "USD")
    assert acc.balance_minor == MAX_BALANCE_MINOR


@pytest.mark.regression
def test_create_account_duplicate_email_raises_conflict(accounts_logic: AccountsLogic) -> None:
    accounts_logic.create_account("dup@test.dev", "First", 100, "RUB")
    with pytest.raises(ConflictError, match="already exists"):
        accounts_logic.create_account("DUP@test.dev", "Second", 200, "RUB")


@pytest.mark.smoke
def test_get_account_returns_created_record(accounts_logic: AccountsLogic) -> None:
    created = accounts_logic.create_account("get@test.dev", "Bob", 1000, "EUR")
    fetched = accounts_logic.get_account(created.id)
    assert fetched.id == created.id
    assert fetched.email == "get@test.dev"


@pytest.mark.regression
def test_get_account_missing_raises_not_found(accounts_logic: AccountsLogic) -> None:
    with pytest.raises(NotFoundError):
        accounts_logic.get_account("non-existent-id")


@pytest.mark.regression
def test_get_account_blank_id_raises_validation(accounts_logic: AccountsLogic) -> None:
    with pytest.raises(ValidationError):
        accounts_logic.get_account("   ")


@pytest.mark.regression
def test_list_accounts_pagination_and_currency_filter(accounts_logic: AccountsLogic) -> None:
    for i in range(5):
        accounts_logic.create_account(f"rub{i}@test.dev", f"Rub {i}", 1000, "RUB")
    for i in range(2):
        accounts_logic.create_account(f"usd{i}@test.dev", f"Usd {i}", 1000, "USD")

    page, total = accounts_logic.list_accounts(limit=2, offset=1, currency="RUB")
    assert total == 5
    assert len(page) == 2
    assert all(a.currency == "RUB" for a in page)


@pytest.mark.regression
def test_list_accounts_invalid_pagination_raises(accounts_logic: AccountsLogic) -> None:
    with pytest.raises(ValidationError, match="limit"):
        accounts_logic.list_accounts(limit=101)
    with pytest.raises(ValidationError, match="offset"):
        accounts_logic.list_accounts(offset=-1)
    with pytest.raises(ValidationError, match="currency"):
        accounts_logic.list_accounts(currency="JPY")


@pytest.mark.regression
def test_adjust_balance_credit_and_debit(accounts_logic: AccountsLogic) -> None:
    acc = accounts_logic.create_account("bal@test.dev", "User", 10_000, "RUB")
    credited = accounts_logic.adjust_balance(acc.id, 5_000, "RUB")
    assert credited.balance_minor == 15_000
    debited = accounts_logic.adjust_balance(acc.id, -15_000, "RUB")
    assert debited.balance_minor == 0


@pytest.mark.regression
def test_adjust_balance_rejects_zero_and_overdraft(accounts_logic: AccountsLogic) -> None:
    acc = accounts_logic.create_account("bal2@test.dev", "User", 1_000, "RUB")
    with pytest.raises(ValidationError, match="zero"):
        accounts_logic.adjust_balance(acc.id, 0, "RUB")
    with pytest.raises(PreconditionFailedError, match="insufficient"):
        accounts_logic.adjust_balance(acc.id, -1_001, "RUB")


@pytest.mark.regression
def test_adjust_balance_rejects_currency_mismatch_and_frozen(accounts_logic: AccountsLogic) -> None:
    acc = accounts_logic.create_account("bal3@test.dev", "User", 5_000, "USD")
    with pytest.raises(PreconditionFailedError, match="currency mismatch"):
        accounts_logic.adjust_balance(acc.id, 100, "RUB")

    accounts_logic.update_status(acc.id, "FROZEN")
    with pytest.raises(PreconditionFailedError, match="FROZEN"):
        accounts_logic.adjust_balance(acc.id, 100, "USD")


@pytest.mark.regression
def test_update_status_valid_and_invalid(accounts_logic: AccountsLogic) -> None:
    acc = accounts_logic.create_account("st@test.dev", "User", 100, "RUB")
    frozen = accounts_logic.update_status(acc.id, "FROZEN")
    assert frozen.status == "FROZEN"
    active = accounts_logic.update_status(acc.id, "ACTIVE")
    assert active.status == "ACTIVE"
    with pytest.raises(ValidationError, match="status"):
        accounts_logic.update_status(acc.id, "CLOSED")
