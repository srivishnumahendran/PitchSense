"""CPU quota detection used to size the inference thread pool."""
import os

from runtime_tuning import configure_threads, effective_cpus


def _affinity():
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:
        return os.cpu_count() or 1


def test_quota_is_respected(tmp_path):
    f = tmp_path / "cpu.max"
    f.write_text("200000 100000\n")
    assert effective_cpus(f) == min(2, _affinity())
    f.write_text("150000 100000\n")  # 1.5 CPUs -> 2 threads
    assert effective_cpus(f) == min(2, _affinity())


def test_unlimited_or_missing_falls_back_to_affinity(tmp_path):
    f = tmp_path / "cpu.max"
    f.write_text("max 100000\n")
    assert effective_cpus(f) == _affinity()
    assert effective_cpus(tmp_path / "absent") == _affinity()
    f.write_text("garbage")
    assert effective_cpus(f) == _affinity()


def test_override(monkeypatch):
    import torch
    before = torch.get_num_threads()
    monkeypatch.setenv("PITCHSENSE_TORCH_THREADS", "1")
    try:
        assert configure_threads() == 1
        assert torch.get_num_threads() == 1
    finally:
        torch.set_num_threads(before)
