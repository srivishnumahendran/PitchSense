"""The demo-cache smoke test and tooling must never touch the real demo_cache/."""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
REAL_CACHE = ROOT / "demo_cache"
REAL_OUTPUT = ROOT / "output"


def _tree_fingerprint(root: Path) -> str:
    """Hash of every path + size + mtime under ``root`` (missing → 'absent')."""
    if not root.exists():
        return "absent"
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        st = p.stat()
        h.update(f"{p.relative_to(root)}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    return h.hexdigest()


def test_smoke_test_runs_in_private_dir_and_leaves_real_cache_untouched(tmp_path):
    import smoke_test_demo_cache as smoke

    before_cache = _tree_fingerprint(REAL_CACHE)
    before_output = _tree_fingerprint(REAL_OUTPUT)

    work = tmp_path / "work"
    work.mkdir()
    assert smoke.main(work_root=work) == 0

    # Everything it created is inside its own directory ...
    assert (work / "demo_cache").is_dir()
    assert (work / "output" / "processed_synthetic_demo_test").is_dir()
    # ... and the real project folders are byte-for-byte unchanged.
    assert _tree_fingerprint(REAL_CACHE) == before_cache
    assert _tree_fingerprint(REAL_OUTPUT) == before_output


def test_smoke_test_default_mode_removes_only_its_temp_dir(monkeypatch, tmp_path):
    import smoke_test_demo_cache as smoke

    created = []
    real_mkdtemp = smoke.tempfile.mkdtemp

    def spy_mkdtemp(*a, **kw):
        kw["dir"] = str(tmp_path)
        d = real_mkdtemp(*a, **kw)
        created.append(Path(d))
        return d

    monkeypatch.setattr(smoke.tempfile, "mkdtemp", spy_mkdtemp)
    before_cache = _tree_fingerprint(REAL_CACHE)
    assert smoke.main() == 0
    assert len(created) == 1 and not created[0].exists()
    assert _tree_fingerprint(REAL_CACHE) == before_cache


@pytest.mark.parametrize("target", [REAL_CACHE, REAL_OUTPUT, REAL_CACHE / "x", ROOT])
def test_guard_refuses_protected_project_paths(target):
    import smoke_test_demo_cache as smoke

    with pytest.raises(RuntimeError):
        smoke._assert_private(target, target if target != ROOT else ROOT)


def test_setup_demo_cache_honours_explicit_dirs(tmp_path):
    """--cache-dir/--output-base keep the script away from the real folders."""
    before_cache = _tree_fingerprint(REAL_CACHE)
    res = subprocess.run(
        [sys.executable, "scripts/setup_demo_cache.py",
         "--output-base", str(tmp_path / "out"), "--cache-dir", str(tmp_path / "cache")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 1  # nothing to bundle in an empty output base
    assert "No completed runs" in res.stdout
    assert not (tmp_path / "cache").exists()
    assert _tree_fingerprint(REAL_CACHE) == before_cache
