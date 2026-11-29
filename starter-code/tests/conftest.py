import pytest
from src.spark_session import get_spark


@pytest.fixture(scope="session")
def spark():
    s = get_spark("pytest-gold-layer")
    yield s
    s.stop()
