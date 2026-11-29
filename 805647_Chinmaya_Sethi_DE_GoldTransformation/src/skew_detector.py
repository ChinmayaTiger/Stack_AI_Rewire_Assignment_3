"""Task 6: Programmatic data-skew and bottleneck detection."""

import json
from pathlib import Path
import statistics

DURATION_VARIANCE_THRESHOLD = 1.25
MIN_STRAGGLER_MS = 250.0
PARTITION_SKEW_MULTIPLE = 3.0


def load_run(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def detect_duration_variance(run: dict) -> list[dict]:
    findings = []
    for st in run.get("stages", []):
        summ = st.get("duration_summary", {})
        cv = summ.get("cv", 0.0)
        max_ms = summ.get("max_ms", 0.0)
        med_ms = summ.get("median_ms", 0.0)
        if cv > DURATION_VARIANCE_THRESHOLD and max_ms > MIN_STRAGGLER_MS:
            findings.append({
                "type": "task_duration_variance",
                "stage_id": st.get("stage_id"),
                "stage_name": st.get("name"),
                "cv": cv,
                "median_ms": med_ms,
                "max_ms": max_ms,
                "threshold": DURATION_VARIANCE_THRESHOLD,
            })
    return findings


def detect_spill(run: dict) -> list[dict]:
    findings = []
    for st in run.get("stages", []):
        mem_spill = st.get("memory_bytes_spilled", 0)
        disk_spill = st.get("disk_bytes_spilled", 0)
        if mem_spill > 0 or disk_spill > 0:
            findings.append({
                "type": "spill_event",
                "stage_id": st.get("stage_id"),
                "stage_name": st.get("name"),
                "memory_bytes_spilled": mem_spill,
                "disk_bytes_spilled": disk_spill,
            })
    return findings


def detect_partition_skew(run: dict) -> list[dict]:
    findings = []
    part_counts = [c for c in run.get("partition_row_counts", []) if c > 0]
    if len(part_counts) >= 2:
        med = float(statistics.median(part_counts))
        mx = max(part_counts)
        if med > 0 and (mx / med) > PARTITION_SKEW_MULTIPLE:
            findings.append({
                "type": "partition_row_skew",
                "stage_id": "input_key_distribution",
                "median_rows": med,
                "max_rows": mx,
                "skew_ratio": round(mx / med, 2),
                "threshold_multiple": PARTITION_SKEW_MULTIPLE,
            })

    for st in run.get("stages", []):
        recs = [t.get("records_read", 0) for t in st.get("tasks", []) if t.get("records_read", 0) > 0]
        if len(recs) >= 2:
            med = float(statistics.median(recs))
            mx = max(recs)
            if med > 0 and (mx / med) > PARTITION_SKEW_MULTIPLE and mx > 500:
                findings.append({
                    "type": "stage_partition_skew",
                    "stage_id": st.get("stage_id"),
                    "stage_name": st.get("name"),
                    "median_rows": med,
                    "max_rows": mx,
                    "skew_ratio": round(mx / med, 2),
                    "threshold_multiple": PARTITION_SKEW_MULTIPLE,
                })
    return findings


def build_skew_report(run: dict) -> dict:
    findings = (
        detect_duration_variance(run)
        + detect_spill(run)
        + detect_partition_skew(run)
    )
    return {
        "scenario": run.get("scenario"),
        "label": run.get("label"),
        "flagged": len(findings) > 0,
        "finding_count": len(findings),
        "findings": findings,
    }
