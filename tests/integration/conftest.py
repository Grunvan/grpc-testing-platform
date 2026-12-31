from collections.abc import Callable, Iterator

import pytest

from grpc_platform.generated.platform.v1 import accounts_pb2
from platform_tests.clients.accounts import AccountsClient
from platform_tests.clients.notifications import NotificationsClient
from platform_tests.clients.payments import PaymentsClient
from platform_tests.config import TestSettings
from platform_tests.db.assertions import DatabaseHelper
from platform_tests.factories.accounts import build_account_payload
from platform_tests.kafka.listener import KafkaEventListener


@pytest.fixture(scope="session")
def accounts_client(test_settings: TestSettings) -> Iterator[AccountsClient]:
    client = AccountsClient(test_settings.accounts_addr, timeout=test_settings.rpc_timeout)
    yield client
    client.close()


@pytest.fixture(scope="session")
def payments_client(test_settings: TestSettings) -> Iterator[PaymentsClient]:
    client = PaymentsClient(test_settings.payments_addr, timeout=test_settings.rpc_timeout)
    yield client
    client.close()


@pytest.fixture(scope="session")
def notifications_client(test_settings: TestSettings) -> Iterator[NotificationsClient]:
    client = NotificationsClient(
        test_settings.notifications_addr, timeout=test_settings.rpc_timeout
    )
    yield client
    client.close()


@pytest.fixture(scope="session")
def db_helper(test_settings: TestSettings) -> Iterator[DatabaseHelper]:
    helper = DatabaseHelper(test_settings.database_url)
    yield helper
    helper.close()


@pytest.fixture(scope="session")
def kafka_listener(test_settings: TestSettings) -> Iterator[KafkaEventListener]:
    listener = KafkaEventListener(
        bootstrap_servers=test_settings.kafka_bootstrap_servers,
        topic=test_settings.kafka_payments_topic,
    )
    yield listener
    listener.close()


@pytest.fixture
def make_account(
    accounts_client: AccountsClient,
) -> Callable[..., accounts_pb2.Account]:
    def _create(
        *,
        initial_balance_minor: int = 100_000,
        currency: str = "RUB",
        email: str | None = None,
        full_name: str | None = None,
    ) -> accounts_pb2.Account:
        payload = build_account_payload(
            email=email,
            full_name=full_name,
            initial_balance_minor=initial_balance_minor,
            currency=currency,
        )
        return accounts_client.create_account(
            email=payload.email,
            full_name=payload.full_name,
            initial_balance_minor=payload.initial_balance_minor,
            currency=payload.currency,
        )

    return _create


@pytest.fixture
def account_pair(
    make_account: Callable[..., accounts_pb2.Account],
) -> tuple[accounts_pb2.Account, accounts_pb2.Account]:
    sender = make_account(initial_balance_minor=100_000, currency="RUB")
    receiver = make_account(initial_balance_minor=10_000, currency="RUB")
    return sender, receiver
