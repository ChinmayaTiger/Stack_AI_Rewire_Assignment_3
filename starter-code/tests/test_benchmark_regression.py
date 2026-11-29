import json
from src import config


def test_approved_optimization_does_not_worsen_wall_clock():
    bench_file = config.ARTIFACTS_DIR / "benchmark_suite.json"
    assert bench_file.exists()
    data = json.loads(bench_file.read_text(encoding="utf-8"))
    comp = data["g3_comparison"]
    assert comp["after_wall_clock_sec"] <= comp["before_wall_clock_sec"] * 1.15
