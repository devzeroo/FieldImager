"""install.sh reads its own clone with git while running as root (SDD 20.2, 20.3)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

INSTALL = Path(__file__).resolve().parents[2] / "scripts" / "install.sh"
NOBODY = 65534


def repo_git_definition() -> str:
    match = re.search(r"^repo_git\(\) \{.*\}$", INSTALL.read_text(encoding="utf-8"), re.M)
    assert match, "install.sh defines repo_git()"
    return match.group(0)


def test_install_sh_reads_the_clone_only_through_repo_git():
    lines = [
        line
        for line in INSTALL.read_text(encoding="utf-8").splitlines()
        if re.search(r"\bgit -C\b", line) and not line.startswith("repo_git()")
    ]
    assert lines == []


@pytest.mark.req("FR-026")
@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() != 0, reason="needs root")
@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_the_release_tag_is_found_in_a_clone_owned_by_another_user(tmp_path):
    # The touch-screen update runs install.sh as root from systemd, with no SUDO_UID.
    repo = tmp_path / "FieldImager"
    repo.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("SUDO_")}
    env.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid")
    env.update(GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    git = ["git", "-c", f"safe.directory={repo}", "-C", str(repo)]
    subprocess.run([*git, "init", "-q"], check=True, env=env)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "release"], check=True, env=env)
    subprocess.run([*git, "tag", "v9.9.9"], check=True, env=env)
    for path in [repo, *repo.rglob("*")]:
        os.lchown(path, NOBODY, NOBODY)

    plain = subprocess.run(
        ["git", "-C", str(repo), "describe", "--exact-match", "--tags"],
        capture_output=True,
        text=True,
        env=env,
    )
    assert plain.returncode != 0 and "dubious ownership" in plain.stderr  # the trap

    script = f'REPO="{repo}"\n{repo_git_definition()}\nrepo_git describe --exact-match --tags\n'
    found = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env)
    assert found.returncode == 0, found.stderr
    assert found.stdout.strip() == "v9.9.9"
