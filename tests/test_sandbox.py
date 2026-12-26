import os

import pytest


def test_buggy_and_fixed_builds_differ(sandbox, envs):
    script = "import toy\nprint(toy.add(2, 2))"
    assert sandbox.run(script, envs["buggy"]).output.strip() == "0"
    assert sandbox.run(script, envs["fixed"]).output.strip() == "4"


def test_git_history_is_not_available(envs):
    assert not (envs["buggy"].src / ".git").exists()


def test_no_network(sandbox, envs):
    if sandbox.backend == "local":
        pytest.skip("local backend has no isolation")
    result = sandbox.run("import socket\nsocket.create_connection(('1.1.1.1', 443), 3)", envs["buggy"])
    assert result.exit_code != 0 and "OSError" in (result.facts["exception"] or "")


def test_keys_are_not_visible(sandbox, envs, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "secret-value")
    result = sandbox.run("import os\nprint(dict(os.environ))", envs["buggy"])
    assert result.exit_code == 0 and "secret-value" not in result.output


def test_timeout_kills_the_script(sandbox, envs):
    old, sandbox.timeout = sandbox.timeout, 2
    try:
        result = sandbox.run("import time\ntime.sleep(60)", envs["buggy"])
    finally:
        sandbox.timeout = old
    assert result.timed_out and result.seconds < 15


def test_runs_do_not_share_files(sandbox, envs):
    script = "import os\nprint(os.path.exists('x'))\nopen('x', 'w').write('1')"
    assert [sandbox.run(script, envs["buggy"]).output.strip() for _ in range(2)] == ["False", "False"]


@pytest.mark.skipif(os.environ.get("BW_TEST_BACKEND") != "docker", reason="docker only")
def test_docker_host_files_and_library_are_protected(sandbox, envs):
    script = ("import toy\ntry:\n    open(toy.__file__, 'a').write('x'); print('WRITABLE')\n"
              "except OSError: print('read-only')")
    assert "read-only" in sandbox.run(script, envs["buggy"]).output
