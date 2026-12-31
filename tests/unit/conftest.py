import pytest

from grpc_platform.services.accounts.logic import AccountsLogic
from grpc_platform.services.notifications.logic import NotificationsLogic
from grpc_platform.services.payments.logic import PaymentsLogic
from tests.unit.fakes import (
    InMemoryAccountRepo,
    InMemoryNotificationRepo,
    InMemoryPaymentRepo,
    RecordingEventPublisher,
)


@pytest.fixture
def account_repo() -> InMemoryAccountRepo:
    return InMemoryAccountRepo()


@pytest.fixture
def accounts_logic(account_repo: InMemoryAccountRepo) -> AccountsLogic:
    return AccountsLogic(account_repo)


@pytest.fixture
def payment_repo(account_repo: InMemoryAccountRepo) -> InMemoryPaymentRepo:
    return InMemoryPaymentRepo(account_repo)


@pytest.fixture
def event_publisher() -> RecordingEventPublisher:
    return RecordingEventPublisher()


@pytest.fixture
def payments_logic(
    payment_repo: InMemoryPaymentRepo,
    event_publisher: RecordingEventPublisher,
) -> PaymentsLogic:
    return PaymentsLogic(repo=payment_repo, publisher=event_publisher)


@pytest.fixture
def notification_repo() -> InMemoryNotificationRepo:
    return InMemoryNotificationRepo()


@pytest.fixture
def notifications_logic(notification_repo: InMemoryNotificationRepo) -> NotificationsLogic:
    return NotificationsLogic(notification_repo)
