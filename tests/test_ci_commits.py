from scripts.ci_commits import select_commits


def test_push_keeps_older_commits_and_checks_tip_once():
    def list_range(base, head):
        assert (base, head) == ("base", "tip")
        return ["broken-middle", "tip"]

    assert select_commits("push", {"before": "base"}, "tip", list_range=list_range) == [
        "broken-middle",
        "tip",
    ]


def test_first_push_uses_default_branch():
    def list_range(base, head):
        assert (base, head) == ("refs/remotes/origin/master", "tip")
        return ["earlier", "tip"]

    event = {"before": "0" * 40, "repository": {"default_branch": "master"}}
    assert select_commits("push", event, "tip", list_range=list_range) == [
        "earlier",
        "tip",
    ]


def test_pull_request_checks_history_and_merge_result():
    def list_range(base, head):
        assert (base, head) == ("base", "tip")
        return ["broken-middle", "tip"]

    event = {"pull_request": {"base": {"sha": "base"}, "head": {"sha": "tip"}}}
    assert select_commits("pull_request", event, "merge", list_range=list_range) == [
        "broken-middle",
        "tip",
        "merge",
    ]
