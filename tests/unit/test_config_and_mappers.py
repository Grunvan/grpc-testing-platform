import pytest

from grpc_platform.config import get_settings
from grpc_platform.logging import configure_logging
from grpc_platform.services.mappers import (
    ACCOUNT_STATUS_FROM_PROTO,
    ACCOUNT_STATUS_TO_PROTO,
    CURRENCY_FROM_PROTO,
    CURRENCY_TO_PROTO,
    NOTIFICATION_TYPE_TO_PROTO,
    PAYMENT_STATUS_TO_PROTO,
)
from platform_tests.config import get_test_settings


@pytest.mark.smoke
def test_settings_defaults_load_cleanly() -> None:
    svc = get_settings()
    assert svc.accounts_port == 50051
    assert svc.payments_port == 50052
    assert svc.notifications_port == 50053

    tst = get_test_settings()
    assert tst.rpc_timeout > 0
    assert tst.kafka_payments_topic == "payments.events"


@pytest.mark.regression
def test_configure_logging_accepts_standard_levels() -> None:
    configure_logging("DEBUG")
    configure_logging("INFO")


@pytest.mark.regression
def test_proto_enum_mappers_are_bijective() -> None:
    for proto_val, name in CURRENCY_FROM_PROTO.items():
        assert CURRENCY_TO_PROTO[name] == proto_val
    for proto_val, name in ACCOUNT_STATUS_FROM_PROTO.items():
        assert ACCOUNT_STATUS_TO_PROTO[name] == proto_val
    assert set(PAYMENT_STATUS_TO_PROTO.keys()) == {
        "PENDING",
        "PROCESSING",
        "COMPLETED",
        "FAILED",
        "CANCELLED",
    }
    assert set(NOTIFICATION_TYPE_TO_PROTO.keys()) == {
        "PAYMENT_CREATED",
        "PAYMENT_COMPLETED",
        "PAYMENT_FAILED",
    }
