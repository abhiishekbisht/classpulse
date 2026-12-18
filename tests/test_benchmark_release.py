"""Release benchmark entry-point regressions."""

from ml.benchmark_release import run_benchmark


def test_d1_release_benchmark_smoke():
    summary = run_benchmark(workload_seconds=2, cpu_seconds=2)
    assert summary["benchmark_id"] == "D1_release_benchmark"
    assert summary["mps"]["frames_processed"] == 4
    assert summary["cpu_comparison"]["frames_processed"] == 4
    assert summary["mps"]["mid_seek_query_ok"]
