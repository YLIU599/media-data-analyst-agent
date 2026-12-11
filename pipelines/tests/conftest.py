from __future__ import annotations

import importlib.util
import shutil

import pytest


def _spark_available() -> bool:
    return importlib.util.find_spec("pyspark") is not None and importlib.util.find_spec("delta") is not None and shutil.which("java") is not None


def pytest_collection_modifyitems(config, items):
    if _spark_available():
        return
    skip = pytest.mark.skip(reason="PySpark, delta-spark and Java are required (run in CI: pipeline job)")
    for item in items:
        if "spark" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def spark(tmp_path_factory):
    from imdb_lakehouse.session import get_spark

    session = get_spark("imdb-lakehouse-tests", warehouse_dir=str(tmp_path_factory.mktemp("warehouse")))
    yield session
    session.stop()


@pytest.fixture()
def clean_lakehouse(spark):
    for schema in ("imdb_bronze", "imdb_silver", "imdb_gold", "imdb_ops"):
        spark.sql(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    yield spark
