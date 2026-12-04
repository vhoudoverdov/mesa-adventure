"""Ad-hoc, manually-triggered client-side updater for mesa-adventure.

Never runs automatically on startup or on a timer — only runs when the user
explicitly invokes it (e.g. pressing [F5] in-game).
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class UpdateStatus:
    """Result of a manual update attempt."""

    status: str          # "up_to_date" | "updated" | "dirty" | "wrong_branch" | "error"
    message: str
    commits_pulled: int = 0
    old_sha: str = ""
    new_sha: str = ""
    deps_updated: bool = False
    should_restart: bool = False


RunnerFn = Callable[[list[str], Path, float], subprocess.CompletedProcess]


def _default_runner(cmd: list[str], cwd: Path, timeout: float) -> subprocess.CompletedProcess:
    kwargs: dict = {
        "cwd": str(cwd),
        "capture_output": True,
        "text": True,
        "timeout": timeout,
        "check": False,
    }
    if os.name == "nt":
        # Avoid flashing a console window when running git/pip from a GUI app on Windows
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(cmd, **kwargs)


def get_current_sha(repo_dir: Path, *, runner: RunnerFn | None = None) -> str:
    """Return the local repo's short HEAD SHA (strictly local, no network), or '' on error."""
    run = runner or _default_runner
    try:
        res = run(["git", "rev-parse", "--short", "HEAD"], repo_dir, 5.0)
        return (res.stdout or "").strip() if res.returncode == 0 else ""
    except (subprocess.TimeoutExpired, OSError):
        return ""


def _sync_deps_if_changed(
    repo_dir: Path,
    base_sha: str,
    target_sha: str,
    py: str,
    run: RunnerFn,
) -> bool:
    if not (base_sha and target_sha and base_sha != target_sha):
        return False
    diff = run(["git", "diff", "--name-only", f"{base_sha}..{target_sha}"], repo_dir, 8.0)
    changed_files = {line.strip() for line in (diff.stdout or "").splitlines() if line.strip()}
    if "requirements.lock" in changed_files and (repo_dir / "requirements.lock").exists():
        pip_res = run([py, "-m", "pip", "install", "-q", "-r", "requirements.lock"], repo_dir, 120.0)
        return pip_res.returncode == 0
    if "requirements.txt" in changed_files and (repo_dir / "requirements.txt").exists():
        pip_res = run([py, "-m", "pip", "install", "-q", "-r", "requirements.txt"], repo_dir, 120.0)
        return pip_res.returncode == 0
    if "pyproject.toml" in changed_files and (repo_dir / "pyproject.toml").exists():
        pip_res = run([py, "-m", "pip", "install", "-q", "-e", "."], repo_dir, 120.0)
        return pip_res.returncode == 0
    return False


def pull_latest_update(
    repo_dir: Path,
    *,
    branch: str = "main",
    remote: str = "origin",
    boot_sha: str = "",
    python_exe: str | None = None,
    runner: RunnerFn | None = None,
) -> UpdateStatus:
    """Check `remote/branch`, fast-forward if clean and behind, and sync deps if needed."""
    run = runner or _default_runner
    py = python_exe or sys.executable

    try:
        # 1. Verify current branch
        br = run(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo_dir, 8.0)
        if br.returncode != 0:
            err = (br.stderr or br.stdout or "Not a git repository").strip()
            return UpdateStatus("error", f"Update failed: {err}")
        cur_branch = (br.stdout or "").strip()
        if cur_branch != branch:
            return UpdateStatus(
                "wrong_branch",
                f"Update skipped: switch to '{branch}' first (currently on '{cur_branch}').",
            )

        # 2. Ensure working tree has no uncommitted edits
        st = run(["git", "status", "--porcelain"], repo_dir, 8.0)
        if st.returncode != 0:
            return UpdateStatus("error", f"Update failed: {(st.stderr or '').strip() or 'git status error'}")
        if (st.stdout or "").strip():
            return UpdateStatus(
                "dirty",
                "Update skipped: uncommitted local changes detected (commit or stash first).",
            )

        # 3. Record current commit SHA
        sha_res = run(["git", "rev-parse", "--short", "HEAD"], repo_dir, 8.0)
        old_sha = (sha_res.stdout or "").strip() if sha_res.returncode == 0 else ""

        # 4. Fetch latest remote branch
        ft = run(["git", "fetch", remote, branch, "--quiet"], repo_dir, 15.0)
        if ft.returncode != 0:
            err = (ft.stderr or ft.stdout or "Unable to reach remote").strip().splitlines()[0]
            return UpdateStatus("error", f"Update check failed: {err}", old_sha=old_sha)

        # 5. Count incoming commits
        cnt = run(["git", "rev-list", "--count", f"HEAD..{remote}/{branch}"], repo_dir, 8.0)
        if cnt.returncode != 0:
            return UpdateStatus("error", "Update check failed: could not compare commits.", old_sha=old_sha)
        try:
            incoming = int((cnt.stdout or "0").strip())
        except ValueError:
            incoming = 0

        if incoming <= 0:
            if boot_sha and old_sha and old_sha != boot_sha:
                deps_updated = _sync_deps_if_changed(repo_dir, boot_sha, old_sha, py, run)
                return UpdateStatus(
                    status="updated",
                    message=f"Newer version already on disk ({boot_sha} -> {old_sha}) — restarting...",
                    commits_pulled=0,
                    old_sha=boot_sha,
                    new_sha=old_sha,
                    deps_updated=deps_updated,
                    should_restart=True,
                )
            tag = f" ({branch} @ {old_sha})" if old_sha else ""
            return UpdateStatus("up_to_date", f"Already up to date{tag}.", old_sha=old_sha, new_sha=old_sha)

        # 6. Fast-forward pull
        pl = run(["git", "pull", "--ff-only", remote, branch], repo_dir, 30.0)
        if pl.returncode != 0:
            err = (pl.stderr or pl.stdout or "Fast-forward pull failed").strip().splitlines()[0]
            return UpdateStatus("error", f"Update failed: {err}", old_sha=old_sha)

        new_sha_res = run(["git", "rev-parse", "--short", "HEAD"], repo_dir, 8.0)
        new_sha = (new_sha_res.stdout or "").strip() if new_sha_res.returncode == 0 else ""

        # 7. Sync pip dependencies only if requirements.txt or pyproject.toml changed
        diff_base = boot_sha or old_sha
        deps_updated = _sync_deps_if_changed(repo_dir, diff_base, new_sha, py, run)

        s_plural = "commit" if incoming == 1 else "commits"
        sha_note = f" ({diff_base} -> {new_sha})" if (diff_base and new_sha) else ""
        return UpdateStatus(
            status="updated",
            message=f"Updated +{incoming} {s_plural}{sha_note} — restarting...",
            commits_pulled=incoming,
            old_sha=diff_base,
            new_sha=new_sha,
            deps_updated=deps_updated,
            should_restart=True,
        )
    except subprocess.TimeoutExpired:
        return UpdateStatus("error", "Update timed out — check your internet connection.")
    except OSError as exc:
        return UpdateStatus("error", f"Update failed: {exc}")


def spawn_restarted_game(
    repo_dir: Path,
    *,
    argv: list[str] | None = None,
    python_exe: str | None = None,
    popen_fn: Callable[..., object] | None = None,
) -> list[str]:
    """Launch a fresh detached instance of `main.py` preserving CLI flags; returns the command."""
    py = python_exe or sys.executable
    raw_argv = list(sys.argv) if argv is None else list(argv)
    extra_args = raw_argv[1:] if len(raw_argv) > 1 else []
    cmd = [py, str((repo_dir / "main.py").resolve()), *extra_args]

    kwargs: dict = {
        "cwd": str(repo_dir),
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "DETACHED_PROCESS", 0)
        )
    else:
        kwargs["start_new_session"] = True

    spawner = popen_fn or subprocess.Popen
    spawner(cmd, **kwargs)
    return cmd


class ManualUpdater:
    """Runs `pull_latest_update` on a background daemon thread when manually triggered."""

    def __init__(self, repo_dir: Path, *, branch: str = "main", runner: RunnerFn | None = None) -> None:
        self.repo_dir = repo_dir
        self.branch = branch
        self._runner = runner
        self.boot_sha: str = get_current_sha(repo_dir, runner=runner)
        self._lock = threading.Lock()
        self._running = False
        self._result: UpdateStatus | None = None

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._running

    def start(self) -> bool:
        """Start an ad-hoc update check/pull in the background. Returns False if already running."""
        with self._lock:
            if self._running:
                return False
            self._running = True
            self._result = None

        def _worker() -> None:
            res = pull_latest_update(
                self.repo_dir,
                branch=self.branch,
                boot_sha=self.boot_sha,
                runner=self._runner,
            )
            with self._lock:
                self._result = res
                self._running = False

        t = threading.Thread(target=_worker, name="mesa-manual-updater", daemon=True)
        t.start()
        return True

    def poll_result(self) -> UpdateStatus | None:
        """Consume and return the finished UpdateStatus on the main thread, or None if pending/idle."""
        with self._lock:
            res = self._result
            self._result = None
            return res
