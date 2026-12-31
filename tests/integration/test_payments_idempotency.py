import uuid
from concurrent.futures import ThreadPoolExecutor

import allure
import grpc
import pytest

from grpc_platform.generated.platform.v1 import accounts_pb2
from platform_tests.clients.payments import PaymentsClient
from platform_tests.db.assertions import DatabaseHelper
from platform_tests.utils.retry import expect_grpc_error


@allure.feature("Payments Idempotency")
@pytest.mark.regression
@pytest.mark.db
def test_idempotency_replay_returns_same_payment_and_debits_once(
    payments_client: PaymentsClient,
    db_helper: DatabaseHelper,
    account_pair: tuple[accounts_pb2.Account, accounts_pb2.Account],
) -> None:
    sender, receiver = account_pair
    idem_key = f"idem-replay-{uuid.uuid4().hex}"

    first = payments_client.create_payment(
        sender.id, receiver.id, 12_000, "RUB", idempotency_key=idem_key
    )
    second = payments_client.create_payment(
        sender.id, receiver.id, 12_000, "RUB", idempotency_key=idem_key
    )

    assert first.id == second.id
    assert db_helper.count_payments_by_idempotency_key(idem_key) == 1
    db_helper.assert_account_balance(sender.id, 88_000)
    db_helper.assert_account_balance(receiver.id, 22_000)


@allure.feature("Payments Idempotency")
@pytest.mark.regression
def test_idempotency_conflict_with_different_amount_returns_already_exists(
    payments_client: PaymentsClient,
    account_pair: tuple[accounts_pb2.Account, accounts_pb2.Account],
) -> None:
    sender, receiver = account_pair
    idem_key = f"idem-conflict-{uuid.uuid4().hex}"
    payments_client.create_payment(sender.id, receiver.id, 5_000, "RUB", idempotency_key=idem_key)

    with expect_grpc_error(grpc.StatusCode.ALREADY_EXISTS, detail_contains="different payload"):
        payments_client.create_payment(
            sender.id, receiver.id, 9_000, "RUB", idempotency_key=idem_key
        )


@allure.feature("Payments Idempotency")
@pytest.mark.slow
@pytest.mark.db
def test_concurrent_requests_with_same_idempotency_key_debit_once(
    payments_client: PaymentsClient,
    db_helper: DatabaseHelper,
    account_pair: tuple[accounts_pb2.Account, accounts_pb2.Account],
) -> None:
    sender, receiver = account_pair
    idem_key = f"idem-race-{uuid.uuid4().hex}"

    def _call() -> str:
        return payments_client.create_payment(
            sender.id, receiver.id, 15_000, "RUB", idempotency_key=idem_key
        ).id

    with ThreadPoolExecutor(max_workers=6) as pool:
        payment_ids = list(pool.map(lambda _: _call(), range(6)))

    assert len(set(payment_ids)) == 1
    assert db_helper.count_payments_by_idempotency_key(idem_key) == 1
    db_helper.assert_account_balance(sender.id, 85_000)
    db_helper.assert_account_balance(receiver.id, 25_000)
