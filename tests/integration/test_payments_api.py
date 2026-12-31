from collections.abc import Callable

import allure
import grpc
import pytest

from grpc_platform.generated.platform.v1 import accounts_pb2, payments_pb2
from platform_tests.clients.accounts import AccountsClient
from platform_tests.clients.payments import PaymentsClient
from platform_tests.db.assertions import DatabaseHelper
from platform_tests.factories.payments import build_payment_payload
from platform_tests.utils.retry import expect_grpc_error


@allure.feature("Payments")
@pytest.mark.smoke
@pytest.mark.db
def test_create_payment_updates_balances_and_persists(
    payments_client: PaymentsClient,
    db_helper: DatabaseHelper,
    account_pair: tuple[accounts_pb2.Account, accounts_pb2.Account],
) -> None:
    sender, receiver = account_pair
    payload = build_payment_payload(sender.id, receiver.id, amount_minor=30_000, currency="RUB")

    payment = payments_client.create_payment(
        from_account_id=payload.from_account_id,
        to_account_id=payload.to_account_id,
        amount_minor=payload.amount_minor,
        currency=payload.currency,
        idempotency_key=payload.idempotency_key,
        description=payload.description,
    )
    assert payment.status == payments_pb2.PAYMENT_STATUS_COMPLETED
    assert payment.amount.minor_units == 30_000

    fetched = payments_client.get_payment(payment.id)
    assert fetched.id == payment.id

    db_helper.assert_payment_status(payment.id, "COMPLETED")
    db_helper.assert_account_balance(sender.id, 70_000)
    db_helper.assert_account_balance(receiver.id, 40_000)


@allure.feature("Payments")
@pytest.mark.regression
def test_list_payments_returns_transfers_for_both_sides(
    payments_client: PaymentsClient,
    account_pair: tuple[accounts_pb2.Account, accounts_pb2.Account],
) -> None:
    sender, receiver = account_pair
    p1 = payments_client.create_payment(sender.id, receiver.id, 1_000, "RUB")
    p2 = payments_client.create_payment(sender.id, receiver.id, 2_000, "RUB")

    sender_list = payments_client.list_payments(sender.id, limit=10)
    receiver_list = payments_client.list_payments(receiver.id, limit=10)
    assert sender_list.total == 2
    assert receiver_list.total == 2
    assert {p.id for p in sender_list.payments} == {p1.id, p2.id}


@allure.feature("Payments")
@pytest.mark.regression
@pytest.mark.db
def test_create_payment_insufficient_funds_fails_without_balance_change(
    payments_client: PaymentsClient,
    db_helper: DatabaseHelper,
    account_pair: tuple[accounts_pb2.Account, accounts_pb2.Account],
) -> None:
    sender, receiver = account_pair
    with expect_grpc_error(grpc.StatusCode.FAILED_PRECONDITION, detail_contains="insufficient"):
        payments_client.create_payment(sender.id, receiver.id, 100_001, "RUB")

    db_helper.assert_account_balance(sender.id, 100_000)
    db_helper.assert_account_balance(receiver.id, 10_000)


@allure.feature("Payments")
@pytest.mark.regression
def test_create_payment_currency_mismatch_rejected(
    payments_client: PaymentsClient,
    make_account: Callable[..., accounts_pb2.Account],
) -> None:
    rub_acc = make_account(initial_balance_minor=50_000, currency="RUB")
    usd_acc = make_account(initial_balance_minor=0, currency="USD")
    with expect_grpc_error(grpc.StatusCode.FAILED_PRECONDITION, detail_contains="currency"):
        payments_client.create_payment(rub_acc.id, usd_acc.id, 1_000, "RUB")


@allure.feature("Payments")
@pytest.mark.regression
def test_create_payment_frozen_account_rejected(
    accounts_client: AccountsClient,
    payments_client: PaymentsClient,
    account_pair: tuple[accounts_pb2.Account, accounts_pb2.Account],
) -> None:
    sender, receiver = account_pair
    accounts_client.update_status(sender.id, "FROZEN")
    with expect_grpc_error(grpc.StatusCode.FAILED_PRECONDITION, detail_contains="FROZEN"):
        payments_client.create_payment(sender.id, receiver.id, 1_000, "RUB")


@allure.feature("Payments")
@pytest.mark.regression
@pytest.mark.parametrize("bad_amount", [0, -1, -10_000])
def test_create_payment_invalid_amount_returns_invalid_argument(
    payments_client: PaymentsClient,
    account_pair: tuple[accounts_pb2.Account, accounts_pb2.Account],
    bad_amount: int,
) -> None:
    sender, receiver = account_pair
    with expect_grpc_error(grpc.StatusCode.INVALID_ARGUMENT):
        payments_client.create_payment(sender.id, receiver.id, bad_amount, "RUB")


@allure.feature("Payments")
@pytest.mark.regression
def test_create_payment_same_account_and_missing_account_errors(
    payments_client: PaymentsClient,
    make_account: Callable[..., accounts_pb2.Account],
) -> None:
    acc = make_account(initial_balance_minor=50_000, currency="RUB")
    with expect_grpc_error(grpc.StatusCode.INVALID_ARGUMENT, detail_contains="same account"):
        payments_client.create_payment(acc.id, acc.id, 500, "RUB")

    with expect_grpc_error(grpc.StatusCode.NOT_FOUND):
        payments_client.create_payment(acc.id, "00000000-0000-0000-0000-000000000000", 500, "RUB")


@allure.feature("Payments")
@pytest.mark.regression
def test_cancel_completed_payment_returns_failed_precondition(
    payments_client: PaymentsClient,
    account_pair: tuple[accounts_pb2.Account, accounts_pb2.Account],
) -> None:
    sender, receiver = account_pair
    payment = payments_client.create_payment(sender.id, receiver.id, 1_000, "RUB")
    with expect_grpc_error(grpc.StatusCode.FAILED_PRECONDITION, detail_contains="COMPLETED"):
        payments_client.cancel_payment(payment.id)
