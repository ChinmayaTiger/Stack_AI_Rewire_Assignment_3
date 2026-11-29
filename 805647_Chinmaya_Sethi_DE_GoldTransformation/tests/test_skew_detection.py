from src import config, skew_detector


def test_g3_skew_is_flagged():
    g3_files = sorted(config.RUNTIME_METRICS_DIR.glob("metrics_G3_baseline_*.json"))
    assert len(g3_files) > 0
    run = skew_detector.load_run(g3_files[-1])
    rep = skew_detector.build_skew_report(run)
    assert rep["flagged"] is True


def test_g1_baseline_is_not_flagged():
    g1_files = sorted(config.RUNTIME_METRICS_DIR.glob("metrics_G1_baseline_*.json"))
    assert len(g1_files) > 0
    run = skew_detector.load_run(g1_files[-1])
    rep = skew_detector.build_skew_report(run)
    assert rep["flagged"] is False
