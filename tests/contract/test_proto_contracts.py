import copy
from pathlib import Path

import pytest

from grpc_platform.generated.platform.v1 import (
    accounts_pb2,
    common_pb2,
    notifications_pb2,
    payments_pb2,
)
from platform_tests.contracts.checker import (
    extract_schema_snapshot,
    find_breaking_changes,
    lint_descriptors,
    load_baseline,
)

BASELINE_PATH = (
    Path(__file__).resolve().parents[2] / "platform_tests" / "contracts" / "baseline.json"
)
ALL_DESCRIPTORS = [
    common_pb2.DESCRIPTOR,
    accounts_pb2.DESCRIPTOR,
    payments_pb2.DESCRIPTOR,
    notifications_pb2.DESCRIPTOR,
]


@pytest.mark.contract
@pytest.mark.smoke
def test_proto_descriptors_pass_style_lint() -> None:
    issues = lint_descriptors(ALL_DESCRIPTORS)
    assert issues == [], f"Protobuf lint violations: {issues}"


@pytest.mark.contract
@pytest.mark.smoke
def test_proto_schemas_backward_compatible_with_baseline() -> None:
    baseline = load_baseline(BASELINE_PATH)
    current = extract_schema_snapshot(ALL_DESCRIPTORS)
    violations = find_breaking_changes(baseline, current)
    assert violations == [], f"Breaking protobuf changes detected: {violations}"


@pytest.mark.contract
@pytest.mark.parametrize(
    ("service_full_name", "expected_rpcs"),
    [
        (
            "platform.v1.AccountsService",
            {"CreateAccount", "GetAccount", "ListAccounts", "AdjustBalance", "UpdateAccountStatus"},
        ),
        (
            "platform.v1.PaymentsService",
            {
                "CreatePayment",
                "GetPayment",
                "ListPayments",
                "CancelPayment",
                "WatchPaymentStatus",
            },
        ),
        (
            "platform.v1.NotificationsService",
            {"ListNotifications", "MarkAsRead", "GetUnreadCount"},
        ),
    ],
)
def test_expected_services_and_rpcs_registered(
    service_full_name: str,
    expected_rpcs: set[str],
) -> None:
    snap = extract_schema_snapshot(ALL_DESCRIPTORS)
    assert service_full_name in snap["services"]
    assert set(snap["services"][service_full_name].keys()) == expected_rpcs


@pytest.mark.contract
def test_unary_rpcs_follow_request_response_naming() -> None:
    for fd in ALL_DESCRIPTORS:
        for svc in fd.services_by_name.values():
            for method in svc.methods:
                assert method.input_type.name == f"{method.name}Request"
                if not method.server_streaming:
                    assert method.output_type.name == f"{method.name}Response"


@pytest.mark.contract
def test_watch_payment_status_is_server_streaming() -> None:
    snap = extract_schema_snapshot(ALL_DESCRIPTORS)
    watch = snap["services"]["platform.v1.PaymentsService"]["WatchPaymentStatus"]
    assert watch["server_streaming"] is True
    assert watch["client_streaming"] is False


@pytest.mark.contract
def test_checker_detects_removed_service() -> None:
    base = load_baseline(BASELINE_PATH)
    mutated = copy.deepcopy(base)
    del mutated["services"]["platform.v1.NotificationsService"]
    violations = find_breaking_changes(base, mutated)
    assert any("Removed service: platform.v1.NotificationsService" in v for v in violations)


@pytest.mark.contract
def test_checker_detects_removed_rpc() -> None:
    base = load_baseline(BASELINE_PATH)
    mutated = copy.deepcopy(base)
    del mutated["services"]["platform.v1.PaymentsService"]["CancelPayment"]
    violations = find_breaking_changes(base, mutated)
    assert any("Removed RPC: platform.v1.PaymentsService.CancelPayment" in v for v in violations)


@pytest.mark.contract
def test_checker_detects_changed_streaming_flag() -> None:
    base = load_baseline(BASELINE_PATH)
    mutated = copy.deepcopy(base)
    mutated["services"]["platform.v1.PaymentsService"]["WatchPaymentStatus"]["server_streaming"] = (
        False
    )
    violations = find_breaking_changes(base, mutated)
    assert any("server_streaming" in v for v in violations)


@pytest.mark.contract
def test_checker_detects_removed_field_and_changed_type() -> None:
    base = load_baseline(BASELINE_PATH)
    mutated = copy.deepcopy(base)
    del mutated["messages"]["platform.v1.Account"]["2"]
    mutated["messages"]["platform.v1.Money"]["1"]["type"] = 9
    violations = find_breaking_changes(base, mutated)
    assert any("Removed field #2" in v for v in violations)
    assert any("Changed field #1 type on platform.v1.Money" in v for v in violations)


@pytest.mark.contract
def test_checker_detects_removed_enum_value() -> None:
    base = load_baseline(BASELINE_PATH)
    mutated = copy.deepcopy(base)
    del mutated["enums"]["platform.v1.Currency"]["3"]
    violations = find_breaking_changes(base, mutated)
    assert any("enum value 3" in v for v in violations)


@pytest.mark.contract
def test_checker_allows_additive_non_breaking_changes() -> None:
    base = load_baseline(BASELINE_PATH)
    mutated = copy.deepcopy(base)
    mutated["messages"]["platform.v1.Account"]["99"] = {
        "name": "external_ref",
        "type": 9,
        "label": 1,
        "type_name": "",
    }
    mutated["enums"]["platform.v1.Currency"]["4"] = "CURRENCY_CNY"
    assert find_breaking_changes(base, mutated) == []
