import grpc
import pytest
from grpc_health.v1 import health_pb2, health_pb2_grpc
from grpc_reflection.v1alpha import reflection_pb2, reflection_pb2_grpc

from platform_tests.config import TestSettings


@pytest.mark.smoke
@pytest.mark.parametrize(
    ("attr", "service_name"),
    [
        ("accounts_addr", "platform.v1.AccountsService"),
        ("payments_addr", "platform.v1.PaymentsService"),
        ("notifications_addr", "platform.v1.NotificationsService"),
    ],
)
def test_service_health_check_is_serving(
    test_settings: TestSettings,
    attr: str,
    service_name: str,
) -> None:
    addr = getattr(test_settings, attr)
    with grpc.insecure_channel(addr) as channel:
        stub = health_pb2_grpc.HealthStub(channel)
        resp = stub.Check(health_pb2.HealthCheckRequest(service=service_name), timeout=5.0)
        assert resp.status == health_pb2.HealthCheckResponse.SERVING


@pytest.mark.smoke
@pytest.mark.parametrize(
    ("attr", "expected_service"),
    [
        ("accounts_addr", "platform.v1.AccountsService"),
        ("payments_addr", "platform.v1.PaymentsService"),
        ("notifications_addr", "platform.v1.NotificationsService"),
    ],
)
def test_server_reflection_lists_service(
    test_settings: TestSettings,
    attr: str,
    expected_service: str,
) -> None:
    addr = getattr(test_settings, attr)
    with grpc.insecure_channel(addr) as channel:
        stub = reflection_pb2_grpc.ServerReflectionStub(channel)
        req = iter([reflection_pb2.ServerReflectionRequest(list_services="")])
        responses = list(stub.ServerReflectionInfo(req, timeout=5.0))
        service_names = [
            svc.name for resp in responses for svc in resp.list_services_response.service
        ]
        assert expected_service in service_names
