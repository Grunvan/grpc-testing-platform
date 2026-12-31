from pydantic_settings import BaseSettings, SettingsConfigDict


class TestSettings(BaseSettings):
    __test__ = False

    model_config = SettingsConfigDict(env_prefix="TEST_", env_file=".env", extra="ignore")

    accounts_addr: str = "localhost:50051"
    payments_addr: str = "localhost:50052"
    notifications_addr: str = "localhost:50053"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/grpc_platform"
    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_payments_topic: str = "payments.events"
    rpc_timeout: float = 5.0
    kafka_timeout: float = 15.0


def get_test_settings() -> TestSettings:
    return TestSettings()
