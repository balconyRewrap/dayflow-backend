import json
import os
import subprocess
from pathlib import Path


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def select_commits(event_name, event, checkout, *, list_range):
    if event_name == "pull_request":
        pull = event["pull_request"]
        introduced = list_range(pull["base"]["sha"], pull["head"]["sha"])
    elif event_name == "push":
        before = event["before"]
        if not before.strip("0"):
            default_branch = event["repository"]["default_branch"]
            before = f"refs/remotes/origin/{default_branch}"
        introduced = list_range(before, checkout)
    else:
        raise ValueError(f"Unknown CI event: {event_name}")
    return list(dict.fromkeys([*introduced, checkout]))


def list_range(base, head):
    return git("rev-list", "--reverse", "--topo-order", f"{base}..{head}").splitlines()


if __name__ == "__main__":
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    print(
        *select_commits(
            os.environ["GITHUB_EVENT_NAME"],
            event,
            git("rev-parse", "HEAD"),
            list_range=list_range,
        ),
        sep="\n",
    )
