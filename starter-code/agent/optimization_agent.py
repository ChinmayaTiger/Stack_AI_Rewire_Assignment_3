"""Task 7/8: AI optimization agent with metric citation verification and human approval gate."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from src import config


def build_prompt(plan: str, metrics: dict, skew_report: dict) -> str:
    return (
        "Analyze the Spark execution plan, runtime metrics, and skew report below. "
        "Propose 2-4 ranked optimizations in JSON format. Each item MUST include: "
        "id, title, proposed_change, cited_metric, expected_impact, risk_tradeoff. "
        "Never apply changes directly.\n\n"
        f"SKEW REPORT:\n{json.dumps(skew_report, indent=2)}\n\n"
        f"METRICS SUMMARY:\nWall-clock: {metrics.get('wall_clock_sec')}s, "
        f"Shuffle Read: {metrics.get('total_shuffle_read_bytes')}B, "
        f"Spill: {metrics.get('total_disk_spilled_bytes')}B\n\n"
        f"EXECUTION PLAN:\n{plan[:2000]}"
    )


def validate_recommendation(rec: dict, metrics: dict, skew_report: dict | None = None) -> dict:
    """Verify that the cited metric actually exists in the telemetry and supports the claim."""
    cited = str(rec.get("cited_metric", ""))
    valid = False
    reason = "Cited metric not found in collected telemetry."

    findings = (skew_report or {}).get("findings", [])
    for f in findings:
        if any(str(v) in cited for v in f.values() if v is not None):
            valid = True
            reason = f"Verified against skew finding ({f.get('type')}: ratio={f.get('skew_ratio', f.get('cv'))})."
            break

    if not valid:
        for k in ("wall_clock_sec", "total_shuffle_read_bytes", "total_shuffle_write_bytes", "total_disk_spilled_bytes"):
            if k in cited or str(metrics.get(k)) in cited:
                if "spill" in cited.lower() and metrics.get("total_disk_spilled_bytes", 0) == 0 and metrics.get("total_memory_spilled_bytes", 0) == 0:
                    valid = False
                    reason = "REJECTED CLAIM: Recommendation cites disk/memory spill, but observed spill bytes == 0."
                else:
                    valid = True
                    reason = f"Verified against collected runtime metric '{k}'."
                break

    rec_copy = dict(rec)
    rec_copy["evidence_verified"] = valid
    rec_copy["verification_note"] = reason
    return rec_copy


def get_recommendations(plan: str, metrics: dict, skew_report: dict) -> list[dict]:
    """Generate ranked candidate optimizations."""
    candidates = []
    if os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY"):
        try:
            import anthropic
            client = anthropic.Anthropic(
                api_key=os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY"),
                base_url=os.environ.get("ANTHROPIC_BASE_URL", "https://api.ai-gateway.tigeranalytics.com"),
            )
            resp = client.messages.create(
                model=os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5"),
                max_tokens=1024,
                messages=[{"role": "user", "content": build_prompt(plan, metrics, skew_report)}],
            )
            raw = resp.content[0].text
            start, end = raw.find("["), raw.rfind("]") + 1
            if start != -1 and end > start:
                candidates = json.loads(raw[start:end])
        except Exception:
            candidates = []

    if not candidates:
        findings = skew_report.get("findings", [])
        skew_finding = next((f for f in findings if "skew" in f.get("type", "")), None)
        skew_ratio = skew_finding["skew_ratio"] if skew_finding else 1.0
        max_rows = skew_finding["max_rows"] if skew_finding else 0
        med_rows = skew_finding["median_rows"] if skew_finding else 0
        shuffle_b = metrics.get("total_shuffle_read_bytes", 0)

        candidates = [
            {
                "id": "OPT-1",
                "title": "Two-Stage Salted Pre-Aggregation on Skewed customer_id",
                "proposed_change": "Add 4-bucket random salt (_salt) to invoices before initial groupBy(customer_id, plan_id, plan_tier, billing_month, _salt), then aggregate final grain.",
                "cited_metric": f"partition_row_skew: max_rows={max_rows} vs median_rows={med_rows} (skew_ratio={skew_ratio}x > 3.0 threshold)",
                "expected_impact": "Splits the single hot customer partition across 4 worker threads, eliminating single-task straggler bottleneck.",
                "risk_tradeoff": "Introduces an extra pre-aggregation step; outputs remain mathematically identical (SUM is associative).",
            },
            {
                "id": "OPT-2",
                "title": "Composite Key Repartitioning & Shuffle Partition Tuning (4 partitions)",
                "proposed_change": "Repartition input DataFrame across 4 partitions on (customer_id, billing_month) and align spark.sql.shuffle.partitions=4 to match local[4] cores.",
                "cited_metric": f"total_shuffle_read_bytes={shuffle_b} across 8 partitions on 4 CPU cores",
                "expected_impact": "Eliminates second-wave task scheduling overhead on a 4-core machine.",
                "risk_tradeoff": "Adds one upfront repartition exchange; neutral or slight overhead if data is already small.",
            },
            {
                "id": "OPT-3",
                "title": "Increase spark.driver.memory to Mitigate Disk Spill",
                "proposed_change": "Increase spark.driver.memory from 5g to 6g to prevent sort-merge disk spill.",
                "cited_metric": "total_disk_spilled_bytes=0",
                "expected_impact": "Eliminates disk spill during wide shuffles.",
                "risk_tradeoff": "Violates the 8 GB RAM / 5g driver cap guardrail and has zero observed spill to justify it.",
            },
        ]

    validated = [validate_recommendation(c, metrics, skew_report) for c in candidates]
    return validated


def record_decision(
    rec_id: str,
    decision: str,
    reason: str,
    path: str | Path = config.ARTIFACTS_DIR / "approval_record.md",
) -> None:
    if decision not in {"approved", "rejected"}:
        raise ValueError("Decision must be 'approved' or 'rejected'.")
    if not reason or not reason.strip():
        raise ValueError("A one-line reason is required for every human decision.")

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        p.write_text(
            "# Human Optimization Approval Record\n\n"
            "| Timestamp (UTC) | Recommendation ID | Decision | Human Reason |\n"
            "| --- | --- | --- | --- |\n",
            encoding="utf-8",
        )
    ts = datetime.now(timezone.utc).isoformat()
    with p.open("a", encoding="utf-8") as f:
        f.write(f"| {ts} | {rec_id} | **{decision.upper()}** | {reason.strip()} |\n")


def write_report(
    recs: list[dict],
    out_path: str | Path = config.ARTIFACTS_DIR / "g3_recommendation_report.md",
) -> str:
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Scenario G3 AI Optimization Recommendation Report\n"]
    for idx, r in enumerate(recs, 1):
        lines.append(f"## {idx}. [{r['id']}] {r['title']}")
        lines.append(f"- **Proposed Change:** {r['proposed_change']}")
        lines.append(f"- **Cited Metric:** `{r['cited_metric']}`")
        lines.append(f"- **Evidence Validation:** {'PASS' if r.get('evidence_verified') else 'FAIL'} — {r.get('verification_note', '')}")
        lines.append(f"- **Expected Impact:** {r['expected_impact']}")
        lines.append(f"- **Risk / Trade-off:** {r['risk_tradeoff']}\n")
    p.write_text("\n".join(lines), encoding="utf-8")
    return str(p)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skew-report", required=True)
    parser.add_argument("--metrics-file", required=False)
    args = parser.parse_args()

    skew_rep = json.loads(Path(args.skew_report).read_text(encoding="utf-8"))
    if args.metrics_file:
        metrics = json.loads(Path(args.metrics_file).read_text(encoding="utf-8"))
    else:
        candidates = sorted(config.RUNTIME_METRICS_DIR.glob("metrics_G3_baseline_*.json"))
        metrics = json.loads(candidates[-1].read_text(encoding="utf-8")) if candidates else {}

    recs = get_recommendations(metrics.get("execution_plan", ""), metrics, skew_rep)
    rep_path = write_report(recs)
    print(f"Wrote recommendation report to {rep_path}")


if __name__ == "__main__":
    main()
