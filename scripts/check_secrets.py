#!/usr/bin/env python3
"""Dependency-free secret / private-data scanner for this repository.

Scans every file tracked by Git (or the paths given on the command line)
for credential-shaped strings and personal absolute paths.  Findings are
reported as ``path:line  rule`` only -- the matched value is NEVER printed,
so the report is safe to paste into CI logs and issues.

Usage:
    python scripts/check_secrets.py            # scan tracked files
    python scripts/check_secrets.py --staged   # scan files staged for commit
    python scripts/check_secrets.py FILE...    # scan specific files

Exit status: 0 = clean, 1 = findings, 2 = usage / git error.

Intentional exceptions go in ``.secretsignore`` as ``path:rule`` lines.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 5 * 1024 * 1024
BINARY_SUFFIXES = {
    ".pt", ".pth", ".onnx", ".mp4", ".webm", ".mkv", ".avi", ".mov", ".npz",
    ".npy", ".jpg", ".jpeg", ".png", ".gif", ".pyc", ".zip", ".gz", ".ico",
}

RULES: list[tuple[str, re.Pattern[str]]] = [
    ("private-key-block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY")),
    ("aws-access-key-id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("openai-anthropic-key", re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}")),
    ("huggingface-token", re.compile(r"\bhf_[A-Za-z0-9]{30,}\b")),
    # A long literal passed to getpass() is almost always a pasted secret.
    ("getpass-literal", re.compile(r"getpass\(\s*\\?[\"'][A-Za-z0-9+/=_\-]{20,}\\?[\"']\s*\)")),
    # key/secret/token/password = "<long literal>"
    ("credential-assignment", re.compile(
        r"(?i)\b[\w.\[\]\"']*(?:secret|passwd|password|api[_-]?key|access[_-]?key|token)[\w\]\"']*\s*[:=]\s*"
        r"\\?[\"'](?![<$]|\{\{|Enter |your)[A-Za-z0-9+/=_\-]{16,}\\?[\"']")),
    ("clearml-credentials-block", re.compile(r"(?i)\"?secret_key\"?\s*[:=]\s*\"?[A-Za-z0-9+/=_\-]{30,}")),
    # Personal home directories (privacy, not secrecy).  Generic CI / container
    # homes are allowed.
    ("personal-home-path", re.compile(
        r"/(?:Users|home)/(?!runner\b|user\b|USER\b|<|\$|\{|app\b|ubuntu\b|sagemaker-user\b|you\b|name\b)[A-Za-z][\w.-]+/")),
    ("email-address", re.compile(r"\b[A-Za-z0-9._%+-]+@(?!users\.noreply\.github\.com)[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
]

# E-mail addresses that are fine to keep (none by default).
# Placeholder domains, and SSH remotes such as git@github.com (a protocol user, not a person).
EMAIL_ALLOW = re.compile(r"(?:@(?:example\.(?:com|org)|localhost)\b|^git@)")


def _git(*args: str) -> list[str]:
    out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True)
    return [p for p in out.stdout.split("\0") if p]


def load_ignores() -> set[tuple[str, str]]:
    path = ROOT / ".secretsignore"
    ignores: set[tuple[str, str]] = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and ":" in line:
                p, rule = line.rsplit(":", 1)
                ignores.add((p.strip(), rule.strip()))
    return ignores


def scan_text(text: str) -> list[tuple[int, str]]:
    """Return (line_number, rule) pairs. Never returns the matched value."""
    findings: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for rule, rx in RULES:
            m = rx.search(line)
            if not m:
                continue
            if rule == "email-address" and EMAIL_ALLOW.search(m.group(0)):
                continue
            findings.append((lineno, rule))
    return findings


def scan_paths(paths: list[str]) -> list[tuple[str, int, str]]:
    ignores = load_ignores()
    results: list[tuple[str, int, str]] = []
    for rel in paths:
        p = (ROOT / rel) if not Path(rel).is_absolute() else Path(rel)
        if p.suffix.lower() in BINARY_SUFFIXES or not p.is_file():
            continue
        if p.stat().st_size > MAX_BYTES:
            continue
        data = p.read_bytes()
        if b"\0" in data[:4096]:
            continue
        text = data.decode("utf-8", errors="replace")
        for lineno, rule in scan_text(text):
            if (rel, rule) in ignores:
                continue
            results.append((rel, lineno, rule))
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--staged", action="store_true", help="scan files staged for commit")
    ap.add_argument("paths", nargs="*")
    args = ap.parse_args(argv)
    try:
        if args.paths:
            paths = args.paths
        elif args.staged:
            paths = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z")
        else:
            paths = _git("ls-files", "-z")
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        print(f"check_secrets: git failed: {exc}", file=sys.stderr)
        return 2
    results = scan_paths(paths)
    for rel, lineno, rule in results:
        print(f"{rel}:{lineno}  {rule}")
    print(f"check_secrets: scanned {len(paths)} paths, {len(results)} finding(s)",
          file=sys.stderr)
    return 1 if results else 0


if __name__ == "__main__":
    sys.exit(main())
