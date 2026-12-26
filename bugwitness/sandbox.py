"""Builds one environment per revision and runs untrusted scripts in it.

Two phases with different rights:
  install  needs the network, runs no agent code
  run      runs agent code, has no network and never sees API keys
"""
from __future__ import annotations

import hashlib
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

HERE = Path(__file__).parent
MAX_OUTPUT_BYTES = 20_000_000
_prepare_lock = threading.Lock()


class SandboxError(RuntimeError):
    pass


@dataclass
class Env:
    root: str
    package: str
    version: str
    python: str
    sqlite: str

    @property
    def src(self) -> Path:
        return Path(self.root) / "src"

    @property
    def site(self) -> Path:
        return Path(self.root) / "site"


@dataclass
class ExecResult:
    exit_code: int
    output: str
    timed_out: bool
    seconds: float
    facts: dict = field(default_factory=dict)

    @property
    def reports(self) -> list[dict]:
        return self.facts.get("reports") or []

    def to_dict(self) -> dict:
        return asdict(self)


def _limits():
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_OUTPUT_BYTES, MAX_OUTPUT_BYTES))


def _clean_env(**extra: str) -> dict:
    keep = ("PATH", "HOME", "LANG", "TMPDIR", "SYSTEMROOT", "DOCKER_HOST", "DOCKER_CONTEXT")
    return {k: os.environ[k] for k in keep if k in os.environ} | extra


def detect_backend() -> str:
    if shutil.which("docker") and subprocess.run(
        ["docker", "info"], capture_output=True).returncode == 0:
        return "docker"
    if shutil.which("unshare") and subprocess.run(
        ["unshare", "-rn", "true"], capture_output=True).returncode == 0:
        return "unshare"
    raise SandboxError(
        "No sandbox available. Start Docker, or pass --backend local to run scripts "
        "WITHOUT isolation (only for issues you wrote yourself).")


class Sandbox:
    def __init__(self, backend: str = "auto", cache: str | Path = ".bugwitness",
                 image: str = "python:3.12-slim", timeout: int = 60):
        self.backend = detect_backend() if backend == "auto" else backend
        if self.backend not in ("docker", "unshare", "local"):
            raise SandboxError(f"Unknown backend {self.backend!r}")
        self.cache = Path(cache).resolve()
        self.image = image
        self.timeout = timeout

    # ---- install phase -------------------------------------------------
    def prepare(self, repo: str, ref: str, package: str, distribution: str) -> Env:
        runtime = self.image if self.backend == "docker" else sys.version.split()[0]
        key = hashlib.sha256(f"{repo}|{ref}|{runtime}".encode()).hexdigest()[:16]
        root = self.cache / "envs" / key
        ready = root / "ready.json"
        with _prepare_lock:
            if ready.exists():
                return Env(**(json.loads(ready.read_text()) | {"root": str(root)}))
            shutil.rmtree(root, ignore_errors=True)
            (root / "site").mkdir(parents=True)
            self._checkout(repo, ref, root / "src")
            self._install(root)
            env = Env(str(root), package, "", "", "")
            probe = (
                "import importlib.metadata as m, witness\n"
                f"print('VERSION=' + m.version({distribution!r}))\n"
            )
            result = self.run(probe, env)
            if result.exit_code or result.facts.get("import_error"):
                raise SandboxError(f"{package} does not import at {ref}:\n{result.output[-2000:]}")
            env.version = result.output.split("VERSION=")[1].split()[0]
            env.python = result.facts["python"]
            env.sqlite = result.facts["sqlite"]
            # Written last: a crash halfway leaves no ready.json, so the env is rebuilt.
            ready.write_text(json.dumps(asdict(env)))
            return env

    def _checkout(self, repo: str, ref: str, target: Path) -> None:
        mirror = self.cache / "repos" / hashlib.sha256(repo.encode()).hexdigest()[:16]
        if not mirror.exists():
            mirror.parent.mkdir(parents=True, exist_ok=True)
            partial = mirror.with_suffix(".partial")
            shutil.rmtree(partial, ignore_errors=True)
            self._check(["git", "clone", "-q", "--no-checkout", repo, str(partial)])
            partial.rename(mirror)
        target.mkdir(parents=True)
        archive = target.parent / "src.tar"
        # `git archive` leaves .git behind: its log would tell the agent about the fix.
        self._check(["git", "-C", str(mirror), "archive", "-o", str(archive), ref])
        self._check(["tar", "-xf", str(archive), "-C", str(target)])
        archive.unlink()

    def _install(self, root: Path) -> None:
        if self.backend == "docker":
            command = [
                "docker", "run", "--rm", "--user", f"{os.getuid()}:{os.getgid()}",
                "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                "-e", "HOME=/tmp", "-v", f"{root}:/env", self.image, "sh", "-c",
                "cp -r /env/src /tmp/src && python -m pip install -q --no-cache-dir "
                "--disable-pip-version-check --target /env/site /tmp/src",
            ]
            self._check(command, timeout=900)
            return
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "src"
            shutil.copytree(root / "src", copy, symlinks=True)
            if shutil.which("uv"):
                command = ["uv", "pip", "install", "-q", "--python", sys.executable,
                           "--target", str(root / "site"), str(copy)]
            else:
                command = [sys.executable, "-m", "pip", "install", "-q",
                           "--target", str(root / "site"), str(copy)]
            passthrough = {k: v for k, v in os.environ.items() if k.lower() in (
                "https_proxy", "http_proxy", "no_proxy", "ssl_cert_file", "uv_native_tls")}
            self._check(command, timeout=900, env=_clean_env(**passthrough))

    @staticmethod
    def _check(command: list[str], timeout: int = 300, env: dict | None = None) -> None:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout, env=env)
        if done.returncode:
            raise SandboxError(f"{' '.join(command[:4])}... failed:\n{done.stderr[-3000:]}")

    # ---- run phase -----------------------------------------------------
    def run(self, script: str, env: Env) -> ExecResult:
        """Every call gets a fresh, empty working directory."""
        with tempfile.TemporaryDirectory(prefix="bw-", dir=self._scratch()) as tmp:
            work = Path(tmp).resolve()
            (work / "script.py").write_text(script, encoding="utf-8")
            shutil.copy(HERE / "_sandbox_runner.txt", work / "_runner.py")
            shutil.copy(HERE / "_sandbox_witness.txt", work / "witness.py")
            name = f"bw-{uuid.uuid4().hex[:12]}"
            if self.backend == "docker":
                command = [
                    "docker", "run", "--rm", "--name", name, "--network", "none",
                    "--memory", "1g", "--cpus", "1", "--pids-limit", "128",
                    "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                    "--read-only", "--tmpfs", "/tmp:size=256m",
                    "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp",
                    "-e", "PYTHONDONTWRITEBYTECODE=1",
                    "-v", f"{work}:/work", "-v", f"{env.site}:/site:ro", "-w", "/work",
                    self.image, "python", "/work/_runner.py", env.package, "/site", "/work",
                ]
            else:
                command = [sys.executable, "-s", str(work / "_runner.py"), env.package,
                           str(env.site), str(work)]
                if self.backend == "unshare":
                    command = ["unshare", "-rn", *command]
            started = time.monotonic()
            timed_out = False
            log = work / "_output.log"
            with log.open("wb") as sink:
                process = subprocess.Popen(
                    command, stdout=sink, stderr=subprocess.STDOUT, cwd=work,
                    env=_clean_env(PYTHONDONTWRITEBYTECODE="1"),
                    preexec_fn=_limits, start_new_session=True)
                try:
                    code = process.wait(self.timeout)
                except subprocess.TimeoutExpired:
                    timed_out = True
                    if self.backend == "docker":
                        subprocess.run(["docker", "kill", name], capture_output=True)
                    try:
                        os.killpg(process.pid, 9)
                    except ProcessLookupError:
                        pass
                    code = process.wait()
            facts_file = work / "witness.json"
            facts = {}
            if facts_file.is_file() and not facts_file.is_symlink() and not timed_out:
                try:
                    facts = json.loads(facts_file.read_text())
                except ValueError:
                    pass
            output = log.read_text(errors="replace").replace(str(work), "/work")
            output = output.replace(str(env.site), "/site")
            return ExecResult(code, output, timed_out, round(time.monotonic() - started, 2), facts)

    def _scratch(self) -> Path:
        # Inside the project, because Docker Desktop on macOS only shares some host folders.
        scratch = self.cache / "tmp"
        scratch.mkdir(parents=True, exist_ok=True)
        return scratch
