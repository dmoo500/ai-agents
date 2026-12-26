"""Tests for backlog_sweep.py. Run: python -m pytest scripts/test_backlog_sweep.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backlog_sweep as bs  # noqa: E402
import board_update as bu  # noqa: E402

DONE_BODY = "- [x] One\n- [x] Two\n"
PARTIAL_BODY = "- [x] One\n- [ ] Two\n"
NO_TASKS_BODY = "Just a description, no tasks."

OTHER_PR_URL = "https://github.com/music-assistant/frontend/pull/99"


class FakeSweep:
    """Minimal fake for the GitHub REST and GraphQL APIs used by the sweep."""

    def __init__(self, issues, board_status="In Progress", on_board=True, other_open_pr=False):
        self.issues = issues
        self.board_status = board_status
        self.on_board = on_board
        self.other_open_pr = other_open_pr
        self.writes = []
        # The "other" PR links the first issue's number so open_linking_prs picks it up
        issue_no = issues[0]["number"] if issues else 5
        self._other_pr_body = f"Closes music-assistant/backlog#{issue_no}"

    def api(self, method, path, token, body=None, **_):
        if method == "PATCH" and "/issues/" in path:
            self.writes.append(("close", body))
            return {}
        if method == "GET" and "/pulls/" in path:
            # Called by open_linking_prs → pr_texts
            return {"html_url": OTHER_PR_URL, "body": self._other_pr_body}
        if path == "graphql" and "updateProjectV2ItemFieldValue" in (body or {}).get("query", ""):
            self.writes.append(("status", "Done"))
            return {"data": {}}
        if path == "graphql":
            nodes = ([{"id": "item1", "project": {"number": 2},
                       "fieldValueByName": {"name": self.board_status}}]
                     if self.on_board else [])
            return {"data": {
                "organization": {"projectV2": {"id": "p", "field": {"id": "f", "options": [
                    {"id": f"o{i}", "name": n}
                    for i, n in enumerate(["Later", "Next", "In Progress", "Epics", "Done"], 1)]}}},
                "repository": {"issue": {"projectItems": {"nodes": nodes}}}}}
        raise AssertionError(f"unexpected {method} {path}")

    def paged(self, path, token):
        if "issues?state=open" in path:
            return iter(self.issues)
        if path.endswith("/timeline") and self.other_open_pr:
            return iter([{"event": "cross-referenced",
                          "source": {"issue": {"html_url": OTHER_PR_URL, "state": "open"}}}])
        return iter([])


def run(fake, dry_run=False):
    saved = bu.api, bu.paged, dict(os.environ)
    bu.api = fake.api
    bu.paged = fake.paged
    os.environ.update(BOT_TOKEN="t")
    if dry_run:
        os.environ["DRY_RUN"] = "true"
    try:
        return bs.sweep("t", dry_run)
    finally:
        bu.api, bu.paged = saved[0], saved[1]
        os.environ.clear()
        os.environ.update(saved[2])


# --- close_if_done unit tests -------------------------------------------------------------------

def test_skips_incomplete_issue():
    fake = FakeSweep([{"number": 1, "body": PARTIAL_BODY}])
    assert run(fake) == 0 and not fake.writes


def test_skips_issue_with_no_tasks():
    fake = FakeSweep([{"number": 2, "body": NO_TASKS_BODY}])
    assert run(fake) == 0 and not fake.writes


def test_skips_complete_issue_with_open_linking_pr():
    fake = FakeSweep([{"number": 3, "body": DONE_BODY}], other_open_pr=True)
    assert run(fake) == 0 and not fake.writes


def test_skips_complete_issue_in_epics():
    fake = FakeSweep([{"number": 4, "body": DONE_BODY}], board_status="Epics")
    assert run(fake) == 0 and not fake.writes


def test_warns_and_skips_complete_issue_not_on_board():
    fake = FakeSweep([{"number": 5, "body": DONE_BODY}], on_board=False)
    assert run(fake) == 0 and not fake.writes


def test_closes_complete_issue_on_board():
    fake = FakeSweep([{"number": 6, "body": DONE_BODY}])
    assert run(fake) == 1
    assert ("status", "Done") in fake.writes
    assert any(w[0] == "close" and w[1].get("state") == "closed" for w in fake.writes)


def test_dry_run_does_not_write():
    fake = FakeSweep([{"number": 7, "body": DONE_BODY}])
    assert run(fake, dry_run=True) == 1 and not fake.writes


# --- sweep counts multiple issues ---------------------------------------------------------------

def test_sweep_counts_all_closed():
    done1 = {"number": 10, "body": DONE_BODY}
    done2 = {"number": 11, "body": DONE_BODY}
    partial = {"number": 12, "body": PARTIAL_BODY}

    class MultiBoard(FakeSweep):
        def api(self, method, path, token, body=None, **_):
            # The graphql board query must work for both issues
            return super().api(method, path, token, body)

    fake = MultiBoard([done1, done2, partial])
    assert run(fake) == 2
