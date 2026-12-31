from collections.abc import Callable

import allure
import grpc
import pytest

from grpc_platform.generated.platform.v1 import accounts_pb2, common_pb2
from platform_tests.clients.accounts import AccountsClient
from platform_tests.db.assertions import DatabaseHelper
from platform_tests.factories.accounts import build_account_payload
from platform_tests.utils.retry import expect_grpc_error


@allure.feature("Accounts")
@pytest.mark.smoke
@pytest.mark.db
def test_create_and_get_account_persists_in_db(
    accounts_client: AccountsClient,
    db_helper: DatabaseHelper,
) -> None:
    payload = build_account_payload(initial_balance_minor=75_000, currency="RUB")
    created = accounts_client.create_account(
        email=payload.email,
        full_name=payload.full_name,
        initial_balance_minor=payload.initial_balance_minor,
        currency=payload.currency,
        metadata=[("x-trace-id", "int-create-account")],
    )
    fetched = accounts_client.get_account(created.id)
    assert fetched.id == created.id
    assert fetched.email == payload.email.lower()
    assert fetched.balance.minor_units == 75_000
    assert fetched.balance.currency == common_pb2.CURRENCY_RUB
    assert fetched.status == accounts_pb2.ACCOUNT_STATUS_ACTIVE

    db_acc = db_helper.assert_account_balance(created.id, 75_000)
    assert db_acc.email == payload.email.lower()


@allure.feature("Accounts")
@pytest.mark.regression
def test_create_account_duplicate_email_returns_already_exists(
    accounts_client: AccountsClient,
    make_account: Callable[..., accounts_pb2.Account],
) -> None:
    acc = make_account()
    with expect_grpc_error(grpc.StatusCode.ALREADY_EXISTS, detail_contains="already exists"):
        accounts_client.create_account(
            email=acc.email.upper(),
            full_name="Duplicate",
            initial_balance_minor=0,
            currency="RUB",
        )


@allure.feature("Accounts")
@pytest.mark.regression
@pytest.mark.parametrize(
    ("email", "full_name", "balance", "currency"),
    [
        ("not-an-email", "Valid Name", 100, "RUB"),
        ("valid-badname@example.test", "   ", 100, "RUB"),
        ("valid-neg@example.test", "Valid Name", -50, "RUB"),
        ("valid-cur@example.test", "Valid Name", 100, "UNKNOWN"),
    ],
)
def test_create_account_validation_errors(
    accounts_client: AccountsClient,
    email: str,
    full_name: str,
    balance: int,
    currency: str,
) -> None:
    with expect_grpc_error(grpc.StatusCode.INVALID_ARGUMENT):
        accounts_client.create_account(
            email=email,
            full_name=full_name,
            initial_balance_minor=balance,
            currency=currency,
        )


@allure.feature("Accounts")
@pytest.mark.regression
def test_get_nonexistent_account_returns_not_found(accounts_client: AccountsClient) -> None:
    with expect_grpc_error(grpc.StatusCode.NOT_FOUND):
        accounts_client.get_account("00000000-0000-0000-0000-000000000000")


@allure.feature("Accounts")
@pytest.mark.regression
def test_list_accounts_filters_by_currency(
    accounts_client: AccountsClient,
    make_account: Callable[..., accounts_pb2.Account],
) -> None:
    eur_acc = make_account(currency="EUR", initial_balance_minor=5_000)
    resp = accounts_client.list_accounts(limit=50, offset=0, currency="EUR")
    assert resp.total >= 1
    assert any(a.id == eur_acc.id for a in resp.accounts)
    assert all(a.balance.currency == common_pb2.CURRENCY_EUR for a in resp.accounts)


@allure.feature("Accounts")
@pytest.mark.regression
@pytest.mark.db
def test_adjust_balance_and_overdraft_rejection(
    accounts_client: AccountsClient,
    db_helper: DatabaseHelper,
    make_account: Callable[..., accounts_pb2.Account],
) -> None:
    acc = make_account(initial_balance_minor=20_000, currency="RUB")
    credited = accounts_client.adjust_balance(acc.id, 15_000, "RUB")
    assert credited.balance.minor_units == 35_000
    db_helper.assert_account_balance(acc.id, 35_000)

    debited = accounts_client.adjust_balance(acc.id, -10_000, "RUB")
    assert debited.balance.minor_units == 25_000
    db_helper.assert_account_balance(acc.id, 25_000)

    with expect_grpc_error(grpc.StatusCode.FAILED_PRECONDITION, detail_contains="insufficient"):
        accounts_client.adjust_balance(acc.id, -25_001, "RUB")
    db_helper.assert_account_balance(acc.id, 25_000)


@allure.feature("Accounts")
@pytest.mark.regression
def test_frozen_account_rejects_balance_adjustment(
    accounts_client: AccountsClient,
    make_account: Callable[..., accounts_pb2.Account],
) -> None:
    acc = make_account(initial_balance_minor=10_000, currency="USD")
    frozen = accounts_client.update_status(acc.id, "FROZEN")
    assert frozen.status == accounts_pb2.ACCOUNT_STATUS_FROZEN

    with expect_grpc_error(grpc.StatusCode.FAILED_PRECONDITION, detail_contains="FROZEN"):
        accounts_client.adjust_balance(acc.id, 1_000, "USD")
