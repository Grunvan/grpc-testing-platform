import grpc
from grpc_health.v1 import health, health_pb2, health_pb2_grpc
from grpc_reflection.v1alpha import reflection


def attach_health_and_reflection(
    server: grpc.Server,
    service_names: list[str],
) -> health.HealthServicer:
    health_servicer = health.HealthServicer()
    health_pb2_grpc.add_HealthServicer_to_server(health_servicer, server)
    health_servicer.set("", health_pb2.HealthCheckResponse.SERVING)
    for name in service_names:
        health_servicer.set(name, health_pb2.HealthCheckResponse.SERVING)

    full_names = [
        *service_names,
        health.SERVICE_NAME,
        reflection.SERVICE_NAME,
    ]
    reflection.enable_server_reflection(full_names, server)
    return health_servicer
