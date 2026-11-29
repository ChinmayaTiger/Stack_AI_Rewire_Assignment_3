"""Task 1: Reusable SparkSession factory reading settings from spark_conventions/SKILL.md."""

import os
import re
import sys
from pathlib import Path
from pyspark.sql import SparkSession
from . import config


def load_spark_settings(skill_path: Path = config.SPARK_SKILL) -> dict:
    """Parse the markdown config table from .claude/skills/spark_conventions/SKILL.md."""
    text = Path(skill_path).read_text(encoding="utf-8")
    settings = {}
    for line in text.splitlines():
        m = re.match(r"^\|\s*`([^`]+)`\s*\|\s*`([^`]+)`\s*\|", line.strip())
        if m:
            settings[m.group(1).strip()] = m.group(2).strip()
    settings["spark.sql.adaptive.enabled"] = "false"
    settings["spark.sql.adaptive.coalescePartitions.enabled"] = "false"
    settings["spark.sql.adaptive.skewJoin.enabled"] = "false"
    return settings


def get_spark(app_name: str = "gold-layer", shuffle_partitions_override: int | None = None) -> SparkSession:
    """Build and return a local SparkSession constrained to 8 GB RAM / 4 CPU cores."""
    os.environ["PYSPARK_PYTHON"] = sys.executable
    os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable
    for h_cand in [os.environ.get("HADOOP_HOME"), r"C:\hadoop", r"D:\hadoop"]:
        if h_cand and Path(h_cand, "bin", "winutils.exe").exists():
            os.environ["HADOOP_HOME"] = str(h_cand)
            os.environ["hadoop.home.dir"] = str(h_cand)
            bin_dir = str(Path(h_cand) / "bin")
            if bin_dir not in os.environ.get("PATH", ""):
                os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
            break

    settings = load_spark_settings()
    master = settings.get("spark.master", "local[4]")
    driver_mem = settings.get("spark.driver.memory", "5g")

    if master != "local[4]":
        master = "local[4]"
    if int(re.sub(r"[^0-9]", "", driver_mem) or "5") > 5:
        driver_mem = "5g"

    builder = (
        SparkSession.builder
        .appName(app_name)
        .master(master)
        .config("spark.driver.memory", driver_mem)
        .config("spark.driver.maxResultSize", settings.get("spark.driver.maxResultSize", "1g"))
        .config("spark.serializer", settings.get("spark.serializer", "org.apache.spark.serializer.KryoSerializer"))
        .config("spark.sql.shuffle.partitions", str(shuffle_partitions_override or settings.get("spark.sql.shuffle.partitions", "8")))
        .config("spark.default.parallelism", settings.get("spark.default.parallelism", "8"))
        .config("spark.sql.parquet.compression.codec", settings.get("spark.sql.parquet.compression.codec", "snappy"))
        .config("spark.sql.adaptive.enabled", settings.get("spark.sql.adaptive.enabled", "false"))
        .config("spark.sql.adaptive.coalescePartitions.enabled", settings.get("spark.sql.adaptive.coalescePartitions.enabled", "false"))
        .config("spark.sql.adaptive.skewJoin.enabled", settings.get("spark.sql.adaptive.skewJoin.enabled", "false"))
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.enabled", "true").config("spark.driver.extraJavaOptions", "-Djava.library.path=C:/hadoop/bin")
    )
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    return spark
