"""Builds one environment per revision and runs untrusted scripts in it.

Two phases with different rights:
  install  needs the network, runs no agent code
  run      runs agent code, has no network and never sees API keys
"""
from __future__ import annotations

import hashlib
import json
import os
import re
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
LAYOUT = "2"  # change when prepare() produces something different, so old envs are rebuilt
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


def _clean_facts(raw: str) -> dict:
    """The file was written next to untrusted code, so its shape is checked. {} means no facts."""
    try:
        data = json.loads(raw)
        reports = [{"bug_present": r["bug_present"], "expected": str(r.get("expected"))[:500],
                    "observed": str(r.get("observed"))[:500]} for r in data["reports"]]
        if type(data["target_calls"]) is not int or \
                any(type(r["bug_present"]) is not bool for r in reports):
            return {}
        text = {k: None if data.get(k) is None else str(data[k])[:1000]
                for k in ("import_error", "exception", "python", "sqlite")}
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return {}
    return text | {"reports": reports, "target_calls": data["target_calls"]}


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
        key = hashlib.sha256(f"{LAYOUT}|{repo}|{ref}|{runtime}".encode()).hexdigest()[:16]
        root = self.cache / "envs" / key
        ready = root / "ready.json"
        with _prepare_lock:
            if ready.exists():
                return Env(**(json.loads(ready.read_text()) | {"root": str(root)}))
            shutil.rmtree(root, ignore_errors=True)
            (root / "site").mkdir(parents=True)
            self._checkout(repo, ref, root / "src")
            self._install(root)
            self._hide_fix(root, package, distribution)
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
    def _hide_fix(root: Path, package: str, distribution: str) -> None:
        """Keep only the library code. A fix commit usually also brings a changelog entry and a
        regression test, which would tell the agent outright that the bug is gone."""
        site, src = root / "site", root / "src"
        for name in ("tests", "test"):
            for folder in [site / name, *(site / package).rglob(name)]:
                shutil.rmtree(folder, ignore_errors=True)
        wanted = re.sub(r"[-_.]+", "_", distribution).lower()
        for metadata in site.glob("*.dist-info/METADATA"):
            if re.sub(r"[-_.]+", "_", metadata.parent.name.split("-")[0]).lower() == wanted:
                # Everything after the first empty line is the long description.
                metadata.write_text(metadata.read_text(encoding="utf-8").split("\n\n")[0] + "\n",
                                    encoding="utf-8")
        shutil.rmtree(src)
        src.mkdir()
        if (site / package).is_dir():
            shutil.copytree(site / package, src / package, symlinks=True,
                            ignore=shutil.ignore_patterns("__pycache__"))
        elif (site / f"{package}.py").is_file():
            shutil.copy(site / f"{package}.py", src)
        else:
            raise SandboxError(f"{package} was not installed as a package or a module")

    @staticmethod
    def _check(command: list[str], timeout: int = 300, env: dict | None = None) -> None:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout, env=env)
        if done.returncode:
            raise SandboxError(f"{' '.join(command[:4])}... failed:\n{done.stderr[-3000:]}")

    # ---- run phase -----------------------------------------------------
    def run(self, script: str, env: Env) -> ExecResult:
        """Every call gets a fresh, empty working directory.

        Under Docker the script can write to one host file only (the facts), and its size is
        capped. The output log is never visible to the script: if it were, the script could
        replace it with a link to a host file, and we would read that file for it.
        """
        with tempfile.TemporaryDirectory(prefix="bw-", dir=self._scratch()) as tmp:
            top = Path(tmp).resolve()
            inputs, work, facts_file, log = top / "in", top / "work", top / "facts.json", top / "log"
            inputs.mkdir()
            work.mkdir()
            facts_file.touch()
            (inputs / "script.py").write_text(script, encoding="utf-8")
            shutil.copy(HERE / "_sandbox_runner.txt", inputs / "_runner.py")
            shutil.copy(HERE / "_sandbox_witness.txt", inputs / "witness.py")
            name = f"bw-{uuid.uuid4().hex[:12]}"
            if self.backend == "docker":
                command = [
                    "docker", "run", "--rm", "--name", name, "--network", "none",
                    "--memory", "1g", "--memory-swap", "1g", "--cpus", "1", "--pids-limit", "128",
                    "--ulimit", f"fsize={MAX_OUTPUT_BYTES}",
                    "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                    "--read-only", "--tmpfs", "/tmp:size=256m", "--tmpfs", "/work:size=256m,mode=1777",
                    "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp",
                    "-e", "PYTHONDONTWRITEBYTECODE=1",
                    "-v", f"{inputs}:/in:ro", "-v", f"{facts_file}:/out/witness.json",
                    "-v", f"{env.site}:/site:ro", "-w", "/work", self.image,
                    "python", "/in/_runner.py", env.package, "/site", "/work", "/out/witness.json",
                ]
            else:
                command = [sys.executable, "-s", str(inputs / "_runner.py"), env.package,
                           str(env.site), str(work), str(facts_file)]
                if self.backend == "unshare":
                    command = ["unshare", "-rn", *command]
            started = time.monotonic()
            timed_out = False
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
            facts = {}
            if facts_file.is_file() and not facts_file.is_symlink() and not timed_out:
                facts = _clean_facts(facts_file.read_text(errors="replace"))
            output = log.read_text(errors="replace")
            if self.backend == "docker" and code == 125 and not facts and "docker: " in output:
                # Docker itself failed. That says nothing about the script or the model.
                raise SandboxError(f"docker run failed:\n{output[-2000:]}")
            output = output.replace(str(work), "/work").replace(str(inputs), "/in")
            output = output.replace(str(env.site), "/site")
            return ExecResult(code, output, timed_out, round(time.monotonic() - started, 2), facts)

    def _scratch(self) -> Path:
        # Inside the project, because Docker Desktop on macOS only shares some host folders.
        scratch = self.cache / "tmp"
        scratch.mkdir(parents=True, exist_ok=True)
        return scratch
