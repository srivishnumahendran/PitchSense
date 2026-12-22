"""The secret scanner detects credential shapes and never echoes the value."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

import check_secrets as cs

ROOT = Path(__file__).resolve().parent.parent
FAKE = "Q" * 12 + "w3rTy" * 4  # synthetic, not a real key


def rules(text: str) -> set[str]:
    return {r for _, r in cs.scan_text(text)}


def test_detects_pasted_getpass_secret():
    assert "getpass-literal" in rules(f'os.environ["X"] = getpass("{FAKE}")')


def test_notebook_json_escaped_getpass_secret():
    assert "getpass-literal" in rules(f'"os.environ[\\"X\\"] = getpass(\\"{FAKE}\\")\\n"')


def test_placeholder_prompt_is_clean():
    assert not rules('os.environ["K"] = os.environ.get("K") or getpass("Enter CLEARML_API_ACCESS_KEY: ")')


def test_detects_common_token_shapes():
    assert "private-key-block" in rules("-----BEGIN RSA " + "PRIVATE KEY-----")
    assert "aws-access-key-id" in rules("AKIA" + "ABCDEFGHIJKLMNOP")
    assert "github-token" in rules("ghp_" + "a" * 36)
    assert "credential-assignment" in rules(f'api_key = "{FAKE}"')


def test_detects_personal_paths_but_allows_generic_homes():
    assert "personal-home-path" in rules("/home/" + "jdoe/data/x.yaml")
    assert "personal-home-path" in rules("/Users/" + "someone/project")
    assert not rules("/home/runner/work/repo")
    assert not rules("/path/to/yolo_workspace/datasets")


def test_ssh_remote_is_not_an_email():
    assert not rules("origin -> git@github.com:owner/repo.git")
    assert "email-address" in rules("contact: someone@" + "university.edu")


def test_report_never_contains_the_secret(tmp_path):
    f = tmp_path / "leak.py"
    f.write_text(f'token = "{FAKE}"\n')
    res = subprocess.run([sys.executable, "scripts/check_secrets.py", str(f)],
                         cwd=ROOT, capture_output=True, text=True)
    assert res.returncode == 1
    assert FAKE not in res.stdout + res.stderr
    assert "credential-assignment" in res.stdout


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="not a Git checkout (e.g. Docker image)")
def test_tracked_files_are_clean():
    res = subprocess.run([sys.executable, "scripts/check_secrets.py"], cwd=ROOT,
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stdout
