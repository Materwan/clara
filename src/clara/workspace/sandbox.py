"""Running scripts: one rootless Podman container per run, removed afterwards.

Each run gets: no network (unless the run asks and the gate allows it), a read-only root filesystem, every capability
dropped, `no-new-privileges`, the user Clara runs as (mapped with `--userns=keep-id`), limits on processes, memory and
CPU, a wall-clock timeout, and an **empty environment** (no secret, token or host path; not even the host's proxy
variables). Only the workspace is mounted, read-write, and an empty read-only tmpfs hides its `.git`. A run of a skill's
scripts (`ws_run` with `skill`) also gets that skill's files, read-only, at `/skill`: written from the database into a fresh
folder of the host for this run, and removed when it ends, whatever way it ends (`skill_mount`).

The model gets the exit code and the first 64 KB of output; the whole log (up to 10 MB) is kept in the workspace under
`runs/`, committed with whatever the run changed. There is **no fallback** to a plain process: when rootless Podman does
not work (`clara doctor` says why), `ws_run` is not offered.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import shutil
import tempfile
import time
import uuid
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..db import Database
from ..settings import Settings
from ..timeutil import now_iso, utcnow
from .paths import clean, resolve
from .store import Workspace, WorkspaceError

log = logging.getLogger(__name__)

LOG_MAX_BYTES = 10 * 1024 * 1024
CHECK_TIMEOUT = 60.0
PROBE_TIMEOUT = 1200.0  # the first start of an image can copy all of it (see `Sandbox.probe`)
CANARY_BYTES = 128 * 1024  # more than the 64k tmpfs over `.git`: a repository this big used to make every run fail
PROBE_COMMAND = (
    "(getent hosts example.com || curl -sm3 http://1.1.1.1) >/dev/null 2>&1 && echo NETWORK || echo ISOLATED; "
    "test -e /workspace/.git/canary && echo GIT-VISIBLE || echo GIT-HIDDEN"
)


@dataclass(frozen=True)
class RunResult:
    run_id: int
    exit_code: int | None
    output: str  # the beginning of the output, for the model
    total_bytes: int
    timed_out: bool
    seconds: float
    log_path: str
    commit: str


def podman_args(
    settings: Settings,
    image: str,
    workspace: str,
    workdir: str,
    network: bool,
    timeout: int,
    name: str,
    skill_dir: str = "",
) -> list[str]:
    uid, gid = os.getuid(), os.getgid()
    # noexec: nothing in a skill is run by itself, a script goes through an interpreter (`bash /skill/x.sh`)
    skill = [f"--volume={skill_dir}:/skill:ro,noexec,nosuid,nodev"] if skill_dir else []
    return [
        settings.podman,
        "run",
        "--rm",
        "--name",
        name,
        "--network=" + ("pasta" if network else "none"),
        "--read-only",
        "--cap-drop=all",
        "--security-opt=no-new-privileges",
        "--userns=keep-id",
        f"--user={uid}:{gid}",
        f"--pids-limit={settings.run_pids}",
        f"--memory={settings.run_memory}",
        f"--memory-swap={settings.run_memory}",
        f"--cpus={settings.run_cpus:g}",
        f"--timeout={timeout}",
        "--http-proxy=false",
        "--env=HOME=/tmp",
        "--env=LANG=C.UTF-8",
        f"--volume={workspace}:/workspace:rw",
        *skill,
        # notmpcopyup: podman would otherwise copy the host .git into this tmpfs, which fails ("crun: write: No space
        # left on device") once that copy needs more than 64k, and would put the repository inside the container.
        "--tmpfs=/workspace/.git:ro,size=64k,mode=000,notmpcopyup",
        "--tmpfs=/tmp:rw,size=256m",
        f"--workdir=/workspace/{workdir}".rstrip("/"),
        "--log-driver=none",
        image,
        "bash",
        "-c",
    ]


def _probe_workspace() -> str:
    """A workspace for `Sandbox.probe`: a `.git` with a file bigger than the tmpfs that hides it."""
    root = tempfile.mkdtemp(prefix="clara-probe-")
    git = Path(root, ".git")
    git.mkdir()
    (git / "canary").write_bytes(b"x" * CANARY_BYTES)
    return root


@contextlib.contextmanager
def skill_mount(files: Sequence[tuple[str, bytes]]) -> Iterator[str]:
    """A fresh folder of the host holding a skill's files, for `/skill`: private to the user Clara runs as (folders 0700,
    files 0600; the container is that same user, `--userns=keep-id`), nothing executable, links never made. It is removed
    when the block ends, however it ends (done, failed, timed out, cancelled). A stored path is data from a database that a
    bug could have damaged, so each is checked again here and nothing is written outside the folder."""
    root = tempfile.mkdtemp(prefix="clara-skill-")
    try:
        _write_skill(root, files)
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _write_skill(root: str, files: Sequence[tuple[str, bytes]]) -> None:
    try:
        for path, data in files:
            parts = path.split("/")
            if not path or "\\" in path or "\x00" in path or any(part in ("", ".", "..") for part in parts):
                raise WorkspaceError(f"The skill holds a path that cannot be mounted: {path[:80]!r}.")
            target = Path(root, *parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            # O_EXCL: the same path twice is refused; O_NOFOLLOW: nothing here is a link, and nothing may become one
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
        for folder, _, names in os.walk(root):  # the umask of the server is not ours to guess
            os.chmod(folder, 0o700)
            for name in names:
                os.chmod(os.path.join(folder, name), 0o600)
    except OSError as error:
        raise WorkspaceError(f"The skill's files could not be put in place ({type(error).__name__}).") from None


class Sandbox:
    def __init__(self, settings: Settings, workspace: Workspace, db: Database, image: str):
        self.settings = settings
        self.workspace = workspace
        self.db = db
        self.image = image
        self.ready = False
        self.problem = "not checked yet" if settings.run == "auto" else "CLARA_RUN is set to off"
        self._slots = asyncio.Semaphore(settings.run_slots)
        self._check: asyncio.Task | None = None

    # ------------------------------------------------------------------
    # Is it usable?
    # ------------------------------------------------------------------
    def start(self) -> None:
        if self.settings.run == "auto":
            self._check = asyncio.ensure_future(self.check())

    async def stop(self) -> None:
        if self._check is not None:
            self._check.cancel()

    async def _exec(self, *args: str, timeout: float = CHECK_TIMEOUT) -> tuple[int, str]:
        try:
            process = await asyncio.create_subprocess_exec(
                *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=_minimal_env(), cwd="/"
            )
        except FileNotFoundError:
            return 127, f"{args[0]} is not installed"
        try:
            out, _ = await asyncio.wait_for(process.communicate(), timeout)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            return 124, "timed out"
        return process.returncode or 0, out.decode(errors="replace").strip()

    async def check(self) -> list[tuple[str, bool, str]]:
        """Every check `clara doctor` shows; `ready` only when all pass."""
        results: list[tuple[str, bool, str]] = []
        code, out = await self._exec(self.settings.podman, "info", "--format", "json")
        if code != 0:
            results.append(("podman", False, out[:300] or "podman info failed"))
            return self._done(results)
        try:
            info = json.loads(out)
        except ValueError:
            results.append(("podman", False, "podman info did not answer JSON"))
            return self._done(results)
        host = info.get("host", {})
        version = info.get("version", {}).get("Version", "?")
        results.append(("podman", True, f"version {version}"))
        rootless = bool(host.get("security", {}).get("rootless"))
        results.append(("rootless", rootless, "rootless" if rootless else "podman runs as root: refused"))
        controllers = set(host.get("cgroupControllers") or [])
        cgroup2 = host.get("cgroupVersion") == "v2"
        needed = {"memory", "pids", "cpu"}
        results.append(
            (
                "cgroups",
                cgroup2 and needed <= controllers,
                f"cgroup {host.get('cgroupVersion')}, delegated: {', '.join(sorted(controllers)) or 'none'}",
            )
        )
        id_maps = host.get("idMappings", {})
        mapped = bool(id_maps.get("uidmap")) and bool(id_maps.get("gidmap"))
        results.append(
            ("subuid/subgid", mapped, "ranges found" if mapped else "add ranges to /etc/subuid and /etc/subgid")
        )
        code, out = await self._exec(self.settings.podman, "image", "exists", self.image)
        results.append(
            ("image", code == 0, self.image if code == 0 else f"{self.image} is missing (docs/OPERATIONS.md, step 4)")
        )
        if all(ok for _, ok, _ in results):
            self.problem = "preparing the sandbox image: its first start takes a few minutes"
            ok, detail = await self.probe(self.image)
            results.append(("isolation", ok, detail))
        return self._done(results)

    async def probe(self, image: str) -> tuple[bool, str]:
        """Start `image` the way a run does (same options, same user and user namespace) over a throw-away workspace whose
        `.git` is bigger than the tmpfs that hides it, and check that there is no network and no `.git` inside. With
        `--userns=keep-id`, some Podman versions copy the whole image the first time it starts (minutes on a small
        machine, then seconds): that is paid here, in the background, and not by the first script, which its own
        timeout would kill, again and again."""
        root = await asyncio.to_thread(_probe_workspace)
        name = f"clara-probe-{uuid.uuid4().hex[:6]}"
        begun = time.monotonic()
        try:
            args = podman_args(self.settings, image, root, "", False, 60, name)
            code, out = await self._exec(*args, PROBE_COMMAND, timeout=PROBE_TIMEOUT)
            if code == 124:
                await self._exec(self.settings.podman, "rm", "--force", name, timeout=30)
        finally:
            await asyncio.to_thread(shutil.rmtree, root, ignore_errors=True)
        seconds = time.monotonic() - begun
        if code == 0 and "ISOLATED" in out and "GIT-HIDDEN" in out:
            slow = f" (first start of this image: {seconds:.0f} s)" if seconds > 20 else ""
            return True, "no network inside, no .git" + slow
        return False, out[:300] or f"the test container exited with code {code}"

    def _done(self, results: list[tuple[str, bool, str]]) -> list[tuple[str, bool, str]]:
        failed = [f"{name}: {detail}" for name, ok, detail in results if not ok]
        self.ready = not failed and self.settings.run == "auto"
        self.problem = "" if self.ready else ("; ".join(failed) or self.problem)
        if not self.ready:
            log.warning("scripts are off: %s", self.problem)
        return results

    # ------------------------------------------------------------------
    # A run
    # ------------------------------------------------------------------
    async def run(
        self,
        command: str,
        workdir: str,
        timeout: int,
        network: bool,
        *,
        conversation_id: str | None,
        turn_id: str,
        skill: str = "",
        skill_files: Sequence[tuple[str, bytes]] = (),
    ) -> RunResult:
        """`skill` and `skill_files` (the skill's name, and its files as `path, bytes`) mount that skill at `/skill`."""
        if not self.ready:
            raise WorkspaceError(f"Scripts cannot run: {self.problem}.")
        if not command.strip():
            raise WorkspaceError("The command is empty.")
        timeout = max(1, min(int(timeout or self.settings.run_timeout), self.settings.run_max_timeout))
        folder = clean(workdir)
        if folder and not resolve(self.workspace.root, folder, must_exist=True).is_dir():
            raise WorkspaceError(f"{folder} is not a folder.")
        with skill_mount(skill_files) if skill else contextlib.nullcontext("") as skill_dir:
            return await self._run(command, folder, timeout, network, conversation_id, turn_id, skill, skill_dir)

    async def _run(
        self,
        command: str,
        folder: str,
        timeout: int,
        network: bool,
        conversation_id: str | None,
        turn_id: str,
        skill: str,
        skill_dir: str,
    ) -> RunResult:
        digest = hashlib.sha256(command.encode()).hexdigest()[:32]
        run_id = self.db.insert(
            "INSERT INTO ws_runs (started_at, command_digest, workdir, network, conversation_id, turn_id)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (now_iso(), digest, folder, int(network), conversation_id, turn_id),
        )
        stamp = utcnow().strftime("%Y%m%dT%H%M%SZ")
        log_name = f"runs/{stamp}-{run_id}.log"
        name = f"clara-run-{run_id}-{uuid.uuid4().hex[:6]}"
        args = podman_args(
            self.settings, self.image, str(self.workspace.root), folder, network, timeout, name, skill_dir
        ) + [command]
        begun = time.monotonic()
        async with self._slots:
            exit_code, captured, total, timed_out = await self._spawn(args, timeout + 15, name)
        seconds = time.monotonic() - begun
        timed_out = timed_out or (exit_code not in (0, None) and seconds >= timeout)  # podman's own --timeout killed it
        about_skill = f"# skill: {skill}  (its files are mounted at /skill, read-only)\n" if skill else ""
        header = (
            f"$ {command}\n# workdir: /workspace/{folder}  network: {'on' if network else 'off'}  "
            f"timeout: {timeout}s\n{about_skill}# exit: {exit_code}{'  (timed out)' if timed_out else ''}  "
            f"took: {seconds:.1f}s  output: {total} bytes{' (log cut at 10 MB)' if total > LOG_MAX_BYTES else ''}\n\n"
        )
        log_path = resolve(self.workspace.root, log_name)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_bytes(header.encode() + captured)
        summary = command.strip().splitlines()[0][:100]
        async with self.workspace._lock:  # two commits interleaved would let one `add -A` see the other's gitlink
            commit = await self.workspace.commit(
                self.workspace.message("ws_run", summary, turn_id, conversation_id or "")
            )
        status = "done" if exit_code == 0 and not timed_out else "failed"
        self.db.execute(
            "UPDATE ws_runs SET finished_at = ?, exit_code = ?, timed_out = ?, duration_ms = ?, log_path = ?,"
            " commit_sha = ?, status = ? WHERE id = ?",
            (now_iso(), exit_code, int(timed_out), int(seconds * 1000), log_name, commit, status, run_id),
        )
        shown = captured[: self.settings.run_output_bytes].decode("utf-8", errors="replace")
        return RunResult(run_id, exit_code, shown, total, timed_out, seconds, log_name, commit)

    async def _spawn(self, args: list[str], hard_limit: float, name: str) -> tuple[int | None, bytes, int, bool]:
        process = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=_minimal_env(),
            cwd="/",
        )
        assert process.stdout is not None
        captured = bytearray()
        total = 0
        timed_out = False

        async def read() -> None:
            nonlocal total
            while chunk := await process.stdout.read(65536):  # type: ignore[union-attr]
                total += len(chunk)
                if len(captured) < LOG_MAX_BYTES:
                    captured.extend(chunk[: LOG_MAX_BYTES - len(captured)])

        try:
            await asyncio.wait_for(asyncio.gather(read(), process.wait()), hard_limit)
        except TimeoutError:
            timed_out = True
            await self._exec(self.settings.podman, "kill", name, timeout=15)
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()
        except asyncio.CancelledError:
            await self._exec(self.settings.podman, "kill", name, timeout=15)
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            raise
        return process.returncode, bytes(captured), total, timed_out

    def recover(self) -> int:
        rows = self.db.execute(
            "UPDATE ws_runs SET status = 'interrupted', finished_at = ? WHERE status = 'running'", (now_iso(),)
        ).rowcount
        return rows

    def runs(self, limit: int = 50) -> list[dict]:
        return [dict(row) for row in self.db.all("SELECT * FROM ws_runs ORDER BY id DESC LIMIT ?", (limit,))]


def _minimal_env() -> dict[str, str]:
    """What podman itself needs to find its runtime (never passed into the container: podman does not pass the
    environment unless asked)."""
    keep = (
        "PATH",
        "HOME",
        "XDG_RUNTIME_DIR",
        "USER",
        "LOGNAME",
        "DBUS_SESSION_BUS_ADDRESS",
        "CONTAINERS_CONF",
        "CONTAINERS_STORAGE_CONF",
        "TMPDIR",
    )
    return {key: value for key, value in os.environ.items() if key in keep}
