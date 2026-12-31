import pytest

from platform_tests.config import TestSettings, get_test_settings


@pytest.fixture(scope="session")
def test_settings() -> TestSettings:
    return get_test_settings()
