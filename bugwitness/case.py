"""A case is one GitHub issue plus the code revisions it should be tried against."""
from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class Case:
    id: str
    repo: str               # git URL or local path
    package: str            # import name, e.g. sqlite_utils
    distribution: str       # name on PyPI, e.g. sqlite-utils
    title: str
    body: str
    buggy_ref: str
    fixed_ref: str | None = None   # None for a real, still open issue
    issue_url: str = ""
    issue_created_at: str = ""
    body_source: str = "github-api"
    directory: str = ""

    def ref(self, variant: str) -> str:
        if variant == "buggy":
            return self.buggy_ref
        if variant == "fixed" and self.fixed_ref:
            return self.fixed_ref
        raise ValueError(f"{self.id} has no {variant!r} revision")

    @property
    def golden(self) -> Path:
        return Path(self.directory) / "golden.py"


def load_case(path: str | Path) -> Case:
    path = Path(path)
    if path.is_dir():
        path = path / "case.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["directory"] = str(path.parent)
    return Case(**data)


def load_cases(root: str | Path) -> list[Case]:
    return [load_case(p) for p in sorted(Path(root).glob("*/case.json"))]


def save_case(case: Case, root: str | Path) -> Path:
    directory = Path(root) / case.id
    directory.mkdir(parents=True, exist_ok=True)
    data = asdict(case)
    data.pop("directory")
    target = directory / "case.json"
    target.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def fetch_issue(url: str) -> dict:
    match = re.fullmatch(r"https://github\.com/([\w.-]+)/([\w.-]+)/issues/(\d+)/?", url)
    if not match:
        raise ValueError(f"Not a GitHub issue URL: {url}")
    owner, repo, number = match.groups()
    request = urllib.request.Request(
        f"https://api.github.com/repos/{owner}/{repo}/issues/{number}",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "bugwitness"},
    )
    if os.environ.get("GITHUB_TOKEN"):
        request.add_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
    with urllib.request.urlopen(request, timeout=30) as response:
        issue = json.load(response)
    return {
        "id": f"{repo}-{number}",
        "repo": f"https://github.com/{owner}/{repo}.git",
        "title": issue["title"],
        "body": issue.get("body") or "",
        "issue_url": url,
        "issue_created_at": issue["created_at"],
    }
