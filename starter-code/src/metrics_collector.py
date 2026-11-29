"""Task 5: Execution-plan and runtime-metrics collector via Spark UI REST API + physical plan."""

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import statistics
import urllib.request
from pyspark.sql import DataFrame, SparkSession
from . import config


def capture_plan(df: DataFrame) -> str:
    """Capture formatted logical and physical execution plan string."""
    try:
        return df._jdf.queryExecution().toString()
    except Exception:
        return str(df)


def fetch_stage_metrics(spark: SparkSession) -> list[dict]:
    """Pull stage and task-level runtime metrics from Spark UI REST API (localhost:4040/api/v1)."""
    ui_url = spark.sparkContext.uiWebUrl
    app_id = spark.sparkContext.applicationId
    if not ui_url:
        return []
    stages_url = f"{ui_url}/api/v1/applications/{app_id}/stages"
    try:
        with urllib.request.urlopen(stages_url, timeout=3) as resp:
            raw_stages = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return []

    collected = []
    for st in raw_stages:
        if st.get("status") != "COMPLETE":
            continue
        sid = st.get("stageId")
        attempt = st.get("attemptId", 0)
        detail_url = f"{ui_url}/api/v1/applications/{app_id}/stages/{sid}/{attempt}"
        tasks_data = []
        try:
            with urllib.request.urlopen(detail_url, timeout=3) as dresp:
                detail = json.loads(dresp.read().decode("utf-8"))
                tasks_map = detail.get("tasks", {})
                for tid, tinfo in tasks_map.items():
                    tmetrics = tinfo.get("taskMetrics", {})
                    in_metrics = tmetrics.get("inputMetrics", {})
                    shuf_r = tmetrics.get("shuffleReadMetrics", {})
                    shuf_w = tmetrics.get("shuffleWriteMetrics", {})
                    tasks_data.append({
                        "task_id": tid,
                        "duration_ms": tinfo.get("duration", 0),
                        "records_read": in_metrics.get("recordsRead", 0) + shuf_r.get("recordsRead", 0),
                        "shuffle_read_bytes": shuf_r.get("remoteBytesRead", 0) + shuf_r.get("localBytesRead", 0),
                        "shuffle_write_bytes": shuf_w.get("bytesWritten", 0),
                        "memory_bytes_spilled": tmetrics.get("memoryBytesSpilled", 0),
                        "disk_bytes_spilled": tmetrics.get("diskBytesSpilled", 0),
                    })
        except Exception:
            pass

        stage_rec = {
            "stage_id": sid,
            "name": st.get("name", ""),
            "num_tasks": st.get("numTasks", len(tasks_data)),
            "shuffle_read_bytes": st.get("shuffleReadBytes", 0),
            "shuffle_write_bytes": st.get("shuffleWriteBytes", 0),
            "memory_bytes_spilled": st.get("memoryBytesSpilled", 0),
            "disk_bytes_spilled": st.get("diskBytesSpilled", 0),
            "tasks": tasks_data,
        }
        stage_rec["duration_summary"] = summarize_task_durations(stage_rec)
        collected.append(stage_rec)
    return collected


def summarize_task_durations(stage: dict) -> dict:
    durations = [t["duration_ms"] for t in stage.get("tasks", []) if t.get("duration_ms") is not None]
    if not durations:
        return {"min_ms": 0, "median_ms": 0, "p95_ms": 0, "max_ms": 0, "stddev_ms": 0.0, "cv": 0.0}
    s = sorted(durations)
    med = float(statistics.median(s))
    p95_idx = min(len(s) - 1, math.ceil(0.95 * len(s)) - 1)
    std = float(statistics.stdev(s)) if len(s) > 1 else 0.0
    cv = round(std / med, 4) if med > 0 else 0.0
    return {
        "min_ms": s[0],
        "median_ms": med,
        "p95_ms": s[p95_idx],
        "max_ms": s[-1],
        "stddev_ms": round(std, 2),
        "cv": cv,
    }


def collect_run(
    spark: SparkSession,
    df: DataFrame,
    scenario: str,
    label: str = "run",
    wall_clock_sec: float = 0.0,
    peak_memory_mb: float = 0.0,
    partition_row_counts: list[int] | None = None,
) -> dict:
    plan_str = capture_plan(df)
    stages = fetch_stage_metrics(spark)
    total_shuffle_read = sum(s.get("shuffle_read_bytes", 0) for s in stages)
    total_shuffle_write = sum(s.get("shuffle_write_bytes", 0) for s in stages)
    total_mem_spill = sum(s.get("memory_bytes_spilled", 0) for s in stages)
    total_disk_spill = sum(s.get("disk_bytes_spilled", 0) for s in stages)

    return {
        "scenario": scenario,
        "label": label,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "wall_clock_sec": round(wall_clock_sec, 4),
        "peak_memory_mb": round(peak_memory_mb, 2),
        "total_shuffle_read_bytes": total_shuffle_read,
        "total_shuffle_write_bytes": total_shuffle_write,
        "total_memory_spilled_bytes": total_mem_spill,
        "total_disk_spilled_bytes": total_disk_spill,
        "partition_row_counts": partition_row_counts or [],
        "stages": stages,
        "execution_plan": plan_str,
    }


def persist_run(record: dict, out_dir: Path = config.RUNTIME_METRICS_DIR) -> str:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    fname = f"metrics_{record['scenario']}_{record['label']}_{ts}.json"
    fpath = out_dir / fname
    fpath.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return str(fpath)
