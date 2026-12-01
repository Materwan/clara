"""Gate 3: the workspace. Path escapes, links, .git, a commit per change, undo, limits, and the sandbox's flags."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import threading

import pytest

from clara.agent.turn import ChatRequest
from clara.app import build_services, extend, open_database
from clara.knowledge.ingest import ExtractedFile
from clara.settings import load_settings
from clara.workspace.paths import PathError, clean, resolve
from clara.workspace.sandbox import podman_args
from clara.workspace.store import WorkspaceError
from conftest import parse_sse
from fakes import calls
from modeset import at_level


@pytest.mark.parametrize("bad", ["/etc/passwd", "../data/clara.db", "a/../../x", ".git/config", "notes/.git/x", "C:/x"])
def test_paths_cannot_leave_the_workspace_or_reach_git(bad):
    with pytest.raises(PathError):
        clean(bad)


def test_links_are_never_followed(services, tmp_path):
    root = services.workspace.root
    outside = tmp_path / "secret.txt"
    outside.write_text("secret")
    os.symlink(outside, root / "link.txt")
    os.symlink(tmp_path, root / "folder")
    with pytest.raises(PathError):
        resolve(root, "link.txt")
    with pytest.raises(PathError):
        resolve(root, "folder/secret.txt")
    with pytest.raises((PathError, WorkspaceError)):
        services.workspace.read_text("link.txt")


async def test_every_change_is_a_commit_and_can_be_undone(services):
    ws = services.workspace
    created = await ws.write("notes/plan.md", "# Plan\n", overwrite=False, message="ws_write: notes/plan.md")
    assert created.action == "created" and created.commit
    edited, count = await ws.edit("notes/plan.md", "# Plan", "# The plan", replace_all=False, message="ws_edit: plan")
    assert count == 1 and ws.read_text("notes/plan.md") == "# The plan\n"
    history = await ws.log("notes/plan.md")
    assert [entry["message"] for entry in history] == ["ws_edit: plan", "ws_write: notes/plan.md"]
    await ws.undo(edited.commit)
    assert ws.read_text("notes/plan.md") == "# Plan\n"
    with pytest.raises(WorkspaceError):
        await ws.write("notes/plan.md", "again", overwrite=False, message="x")


def _plant_fsmonitor(root, tmp_path):
    """A repository inside the workspace whose config makes git run a script that touches a marker file."""
    marker = tmp_path / "ran"
    hook = tmp_path / "hook.sh"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
    hook.chmod(0o755)
    nested = root / "sub"
    nested.mkdir()
    identity = ["-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", str(nested)], check=True)
    subprocess.run(["git", "-C", str(nested), *identity, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    with open(nested / ".git" / "config", "a", encoding="utf-8") as config:
        config.write(f"[core]\n\tfsmonitor = {hook}\n")
    (nested / "a.txt").write_text("x", encoding="utf-8")
    return marker


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
async def test_a_planted_repository_cannot_make_the_hosts_git_run_a_command(services, tmp_path):
    """CODE_REVIEW S1: a script can plant `sub/.git` whose `core.fsmonitor` is a command; git must not run it."""
    ws = services.workspace
    marker = _plant_fsmonitor(ws.root, tmp_path)

    await ws.commit("after a script run")  # git add -A, git status
    assert not marker.exists()

    (ws.root / "b.txt").write_text("y", encoding="utf-8")
    ws.recover()  # the synchronous helper: git status, git add -A
    ws.git_sync("status", "--porcelain")
    assert not marker.exists()


def _plant_filter(root, tmp_path):
    """Audit SEC-1: a committed repository inside the workspace whose `filter.x.clean` (applied to every file by its
    `.gitattributes`) is a command that touches a marker file; the outer `git status` used to run it."""
    marker = tmp_path / "filter-ran"
    nested = root / "n"
    nested.mkdir()
    identity = ["-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", str(nested)], check=True)
    subprocess.run(["git", "-C", str(nested), "config", "filter.x.clean", f"touch {marker}; cat"], check=True)
    (nested / ".gitattributes").write_text("* filter=x\n", encoding="utf-8")
    (nested / "a.txt").write_text("x", encoding="utf-8")
    subprocess.run(["git", "-C", str(nested), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(nested), *identity, "commit", "-q", "-m", "x"], check=True)
    marker.unlink(missing_ok=True)  # the nested commit ran it; only the host's git matters
    os.utime(nested / "a.txt", (0, 0))  # stat no longer matches the nested index: its filter runs on a re-check
    return marker


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
async def test_a_planted_repository_with_a_filter_driver_is_committed_as_plain_files(services, tmp_path):
    """Audit SEC-1: a script's nested repository is removed before `add -A`, so no gitlink is made and git never
    descends into it; its files are committed like any other."""
    ws = services.workspace
    marker = _plant_filter(ws.root, tmp_path)

    commit = await ws.commit("after a script run")
    assert commit and not marker.exists()
    assert not (ws.root / "n" / ".git").exists()
    assert ws.git_sync("ls-files", "-s", "n").split("\n")[0].startswith("100644")  # a file, not a 160000 gitlink
    assert (ws.root / "n" / "a.txt").read_text(encoding="utf-8") == "x"

    os.utime(ws.root / "n" / "a.txt", (0, 0))
    (ws.root / "b.txt").write_text("y", encoding="utf-8")
    ws.recover()
    assert not marker.exists()


def _stage_gitlink(ws, name):
    """Put `name` in the index as a gitlink, as `add -A` did before the fix (or after a repository planted in a race)."""
    head = subprocess.run(["git", "-C", str(ws.root / name), "rev-parse", "HEAD"], capture_output=True, text=True)
    ws.git_sync("update-index", "--add", "--cacheinfo", f"160000,{head.stdout.strip()},{name}")


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
async def test_a_gitlink_in_the_index_and_a_planted_gitmodules_do_not_make_git_descend(services, tmp_path, monkeypatch):
    """Audit SEC-1: a gitlink already in the index (a workspace from before the fix) makes `add -A` descend whatever the
    config says, and a script-written `.gitmodules` with `ignore = none` overrides `diff.ignoreSubmodules`; a repository
    planted after the walk (a script in the other slot) is not removed. None of these may run the nested filter."""
    ws = services.workspace
    marker = _plant_filter(ws.root, tmp_path)
    _stage_gitlink(ws, "n")
    (ws.root / ".gitmodules").write_text('[submodule "n"]\n\tpath = n\n\tignore = none\n', encoding="utf-8")

    with monkeypatch.context() as patch:
        patch.setattr("clara.workspace.store.os.walk", lambda *a, **k: iter(()))  # the walk misses the repository
        assert await ws.commit("after a script run")
    assert not marker.exists()
    assert "160000" not in ws.git_sync("ls-tree", "-r", "HEAD")

    os.utime(ws.root / "n" / "a.txt", (1, 1))
    assert await ws.commit("the next one")  # the walk removes it now: its files are committed
    assert not marker.exists() and not (ws.root / "n" / ".git").exists()
    assert "n/a.txt" in ws.git_sync("ls-files", "n")
    await ws.undo()
    assert not marker.exists()


def _finishes(function, *args, seconds: float = 5.0):
    """What `function` returns or raises; the test fails, instead of hanging, if it is still blocked after `seconds`."""
    box: dict = {}

    def run() -> None:
        try:
            box["result"] = function(*args)
        except BaseException as error:  # reported to the test below
            box["error"] = error

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(seconds)
    assert not thread.is_alive(), f"{function.__name__} is blocked"
    return box


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
async def test_a_named_pipe_left_by_a_script_is_refused_and_never_waited_for(services):
    """Audit (boundaries, high): opening a pipe nobody writes to blocked the event loop on ws_read and ws_search."""
    ws = services.workspace
    os.mkfifo(ws.root / "pipe")
    (ws.root / "notes" / "a.md").write_text("findable\n", encoding="utf-8")

    assert isinstance(_finishes(ws.read_bytes, "pipe")["error"], PathError)
    assert isinstance(_finishes(ws.read_text, "pipe")["error"], PathError)
    assert _finishes(ws.search, "findable")["result"] == ["notes/a.md:1: findable"]  # the pipe is skipped

    async def overwrite() -> None:
        await ws.write("pipe", "x", overwrite=True, message="x")

    with pytest.raises(PathError):
        await asyncio.wait_for(overwrite(), 5)


def test_a_models_regex_runs_on_re2_and_cannot_freeze_the_server(services):
    """Audit SEC-3, DUP-1, PAK-7: `(a+)+$` on Python's `re` takes hours on a 40-character line, on the event loop."""
    ws = services.workspace
    (ws.root / "notes" / "evil.txt").write_text("a" * 5000 + "!\nfound: 42\n", encoding="utf-8")
    project = services.projects.create("Evil").id
    services.projects.add(project, [ExtractedFile("evil.txt", "", "a" * 5000 + "!\nfound: 42\n")])

    assert _finishes(ws.search, "(a+)+$", "", True, seconds=2)["result"] == []
    assert _finishes(services.projects.search, project, "(a+)+$", "", True, seconds=2)["result"] == "No match for '(a+)+$'."
    assert ws.search(r"FOUND: \d+", "", True) == ["notes/evil.txt:2: found: 42"]  # case ignored, as before
    assert services.projects.search(project, r"found: \d+", "", True) == "Matches in 1 file:\nevil.txt:2: found: 42"
    assert ws.search("a+)", "") == []  # a literal search is not a pattern
    for bad in (r"(\d)\1", "(?=x)y"):
        with pytest.raises(WorkspaceError, match="RE2"):
            ws.search(bad, "", True)
        with pytest.raises(ValueError, match="RE2"):
            services.projects.search(project, bad, "", True)


async def test_ws_search_gives_a_bad_pattern_back_as_text(services, llm):
    llm.replies = [calls(("ws_search", {"query": "(?<=a)b", "regex": True})), "Fixed."]
    await services.agent.answer(ChatRequest(message="search", client="cli"))
    result = next(m["content"] for m in llm.seen[-1]["messages"] if m["role"] == "tool")
    assert "not a valid regular expression" in result and "RE2" in result


def test_a_file_bigger_than_the_limit_for_a_file_is_not_read_whole(services):
    """Audit (boundaries, high): a script can write files past the limit, and ws_read took them whole into memory."""
    ws = services.workspace
    ws.max_file_bytes = 10
    (ws.root / "notes" / "ok.txt").write_bytes(b"x" * 10)
    (ws.root / "notes" / "big.txt").write_bytes(b"x" * 11)
    assert ws.read_bytes("notes/ok.txt") == b"x" * 10
    with pytest.raises(WorkspaceError, match="bigger than"):
        ws.read_bytes("notes/big.txt")
    with pytest.raises(WorkspaceError, match="bigger than"):
        ws.read_text("notes/big.txt")


async def test_an_edit_leaves_the_bytes_it_does_not_touch_as_they_were(services):
    """Audit (data integrity, high): ws_edit decoded with errors="replace" and wrote UTF-8 back, so every byte that was
    not UTF-8 in the file (here a Latin-1 é) became U+FFFD, far from the passage that was edited."""
    ws = services.workspace
    (ws.root / "notes" / "old.txt").write_bytes(b"caf\xe9 = coffee\nprice: 3\n")
    change, count = await ws.edit("notes/old.txt", "price: 3", "price: 4", replace_all=False, message="ws_edit: price")
    assert count == 1 and (ws.root / "notes" / "old.txt").read_bytes() == b"caf\xe9 = coffee\nprice: 4\n"
    await ws.edit("notes/old.txt", "coffee", "caf\u00e9 au lait", replace_all=False, message="ws_edit: coffee")
    assert (ws.root / "notes" / "old.txt").read_bytes() == b"caf\xe9 = caf\xc3\xa9 au lait\nprice: 4\n"
    with pytest.raises(WorkspaceError, match="plain text"):
        await ws.edit("notes/old.txt", "price", "pri\udc80ce", replace_all=False, message="x")
    (ws.root / "notes" / "blob.bin").write_bytes(b"\x00\x01abc")
    with pytest.raises(WorkspaceError, match="not a text file"):
        await ws.edit("notes/blob.bin", "abc", "xyz", replace_all=False, message="x")


async def test_the_web_editor_is_not_offered_a_file_it_would_damage(client, services):
    (services.workspace.root / "notes" / "latin.txt").write_bytes(b"caf\xe9\n")
    (services.workspace.root / "notes" / "utf8.txt").write_text("café\n", encoding="utf-8")
    latin = (await client.get("/v1/workspace/file", params={"path": "notes/latin.txt"})).json()
    assert latin["binary"] is True and "content" not in latin
    utf8 = (await client.get("/v1/workspace/file", params={"path": "notes/utf8.txt"})).json()
    assert utf8["binary"] is False and utf8["content"] == "café\n"
    download = await client.get("/v1/workspace/file", params={"path": "notes/latin.txt", "raw": "true"})
    assert download.content == b"caf\xe9\n"  # the bytes themselves are still there to download


async def test_limits(services):
    ws = services.workspace
    ws.max_file_bytes = 10
    with pytest.raises(WorkspaceError):
        await ws.write("big.txt", "x" * 11, overwrite=False, message="x")


async def test_writing_a_note_shows_a_card_and_overwriting_asks(client, services, llm):
    llm.replies = [calls(("ws_write", {"path": "notes/list.md", "content": "- eggs\n"})), "Written."]
    events = parse_sse((await client.post("/v1/chat/stream", json={"message": "make a list"})).text)
    assert {"type": "file", "path": "notes/list.md", "action": "created", "size": 7}.items() <= \
        next(e for e in events if e["type"] == "file").items()
    assert events[-1]["files"][0]["path"] == "notes/list.md"
    llm.replies = [calls(("ws_write", {"path": "notes/list.md", "content": "gone", "overwrite": True})), "Hm."]
    at_level(services, 2)  # an overwrite asks
    await services.agent.answer(ChatRequest(message="replace it", client="cli", wait_for_approvals=False))
    assert services.workspace.read_text("notes/list.md") == "- eggs\n"
    assert services.approvals.list("pending")[0].level == "destructive"


async def test_ws_run_is_not_offered_without_a_working_sandbox(services, llm):
    assert not services.sandbox.ready
    await services.agent.answer(ChatRequest(message="hi", client="cli"))
    offered = {tool["function"]["name"] for tool in llm.seen[-1]["tools"]}
    assert "ws_run" not in offered and "ws_read" in offered


def test_the_container_is_locked_down(services):
    args = podman_args(services.settings, "img", "/w", "sub", False, 120, "run-1")
    joined = " ".join(args)
    for flag in ("--rm", "--network=none", "--read-only", "--cap-drop=all", "--security-opt=no-new-privileges",
                 "--userns=keep-id", "--pids-limit=256", "--memory=1g", "--cpus=2", "--timeout=120",
                 "--http-proxy=false", "--tmpfs=/workspace/.git:ro", "--volume=/w:/workspace:rw"):
        assert flag in joined
    assert "--env-host" not in joined and "--privileged" not in joined
    assert "--network=pasta" in " ".join(podman_args(services.settings, "img", "/w", "", True, 5, "run-2"))


def test_the_tmpfs_over_dot_git_is_not_filled_from_the_host_repository(services):
    """Podman copies the host's `.git` into a `--tmpfs` unless told not to: a fresh `git init` is more than the 64k
    and every run failed ("crun: write: No space left on device"); and the repository was inside the container."""
    (mount,) = [a for a in podman_args(services.settings, "img", "/w", "", False, 5, "run-3") if "/workspace/.git" in a]
    assert mount.startswith("--tmpfs=/workspace/.git:") and "notmpcopyup" in mount.split(":", 1)[1].split(",")


@pytest.mark.parametrize("code, out, ok", [
    (0, "ISOLATED\nGIT-HIDDEN", True), (0, "NETWORK\nGIT-HIDDEN", False), (0, "ISOLATED\nGIT-VISIBLE", False),
    (126, "Error: OCI runtime error: crun: write: No space left on device", False)])
async def test_the_readiness_probe_starts_the_image_as_a_run_does(services, monkeypatch, code, out, ok):
    """Over a `.git` bigger than its tmpfs, with the real options (keep-id included: the first start of an image with it
    can copy the whole image), and with time to do that: a probe that was lighter said "ready" while every run failed."""
    seen = {}

    async def fake_exec(*args, timeout=60.0):
        volume = next(a for a in args if a.startswith("--volume=")).removeprefix("--volume=").split(":")[0]
        seen.update(args=args, timeout=timeout, root=volume, canary=os.path.getsize(f"{volume}/.git/canary"))
        return code, out

    monkeypatch.setattr(services.sandbox, "_exec", fake_exec)
    assert (await services.sandbox.probe("img"))[0] is ok
    assert {"--userns=keep-id", "--read-only", "--network=none"} <= set(seen["args"])
    assert any("notmpcopyup" in a for a in seen["args"])
    assert seen["canary"] > 64 * 1024 and seen["timeout"] >= 600
    assert not os.path.exists(seen["root"])  # the throw-away workspace is gone


async def test_a_probe_that_times_out_removes_its_container(services, monkeypatch):
    calls = []

    async def fake_exec(*args, timeout=60.0):
        calls.append(args)
        return (124, "timed out") if "run" in args else (0, "")

    monkeypatch.setattr(services.sandbox, "_exec", fake_exec)
    assert (await services.sandbox.probe("img")) == (False, "timed out")
    assert calls[-1][1:3] == ("rm", "--force") and calls[-1][3].startswith("clara-probe-")


async def test_podman_is_started_from_the_root_folder(services, tmp_path, monkeypatch):
    """`sudo -u clara clara doctor` from a home directory clara cannot enter: Podman fails with "cannot chdir"."""
    monkeypatch.chdir(tmp_path)
    assert await services.sandbox._exec(shutil.which("pwd") or "/bin/pwd") == (0, "/")


@pytest.mark.skipif(shutil.which("podman") is None, reason="needs rootless podman (integration)")
async def test_a_script_sees_no_network_no_git_and_no_host_files(environ, llm):
    """The real sandbox (the image localhost/clara-sandbox:latest). CI sets CLARA_REQUIRE_SANDBOX=1: no silent skip."""
    settings = load_settings({**environ, "CLARA_RUN": "auto"}, use_file=False)
    db = open_database(settings)
    s = build_services(settings, db, provider_factory=llm.factory)
    extend(s)
    try:
        await s.sandbox.check()
        if not s.sandbox.ready:
            if os.environ.get("CLARA_REQUIRE_SANDBOX") == "1":
                pytest.fail(f"sandbox not ready: {s.sandbox.problem}")
            pytest.skip(f"sandbox not ready: {s.sandbox.problem}")
        result = await s.sandbox.run(
            "ls -a /workspace/.git | wc -l; cat /etc/hostname >/dev/null; env | sort; "
            "(getent hosts example.com && echo NET) || echo NONET; touch made-here", "", 60, False,
            conversation_id=None, turn_id="t")
        assert "NONET" in result.output and "CLARA" not in result.output
        assert s.workspace.exists("made-here") and result.commit
    finally:
        s.traffic.close()
        db.close()
