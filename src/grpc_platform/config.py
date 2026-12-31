from pydantic_settings import BaseSettings, SettingsConfigDict


class ServiceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PLATFORM_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/grpc_platform"
    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_payments_topic: str = "payments.events"
    kafka_notifications_group: str = "notifications-service"

    accounts_host: str = "localhost:50051"
    accounts_port: int = 50051
    payments_port: int = 50052
    notifications_port: int = 50053

    log_level: str = "INFO"
    stream_step_delay_ms: int = 120


def get_settings() -> ServiceSettings:
    return ServiceSettings()
