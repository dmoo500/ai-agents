"""Daily sweep: close any open backlog issue where every requirement is ticked and no open PR still links it.

Catches issues completed by manual ticks or by a tick that happened before board_update ran.
Environment: BOT_TOKEN (writes as Bot-MArley), DRY_RUN (optional, any truthy value).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board_update as bu  # noqa: E402


def close_if_done(issue, token, dry_run=False):
    """
    Close a complete open backlog issue: move it to Done on the board and close it.

    :param issue: GitHub issue object (needs "number" and "body").
    :param token: GitHub token with write access to the backlog repo.
    :param dry_run: When True, log what would happen but make no changes.
    :returns: True when the issue was (or in a dry run would be) closed.
    """
    n, body = issue["number"], issue.get("body") or ""
    if not bu.complete(body):
        return False
    others = bu.open_linking_prs(n, token, None)
    if others:
        print(f"backlog#{n}: all requirements ticked, but {', '.join(others)} still link it — left open")
        return False
    board = bu.board_item(n, token)
    if (board[4] or "").lower() == bu.EPICS.lower():
        print(f"backlog#{n}: all requirements ticked; it's in {bu.EPICS} — left open")
        return False
    if board[3] is None:
        print(f"::warning::backlog#{n}: all requirements ticked but not on the board — a maintainer should decide")
        return False
    if dry_run:
        print(f"[dry-run] backlog#{n}: would move from {board[4]!r} to {bu.DONE!r} and close")
        return True
    bu.set_status(board, bu.DONE, token)
    bu.api("PATCH", f"repos/{bu.ORG}/backlog/issues/{n}", token, {"state": "closed", "state_reason": "completed"})
    print(f"backlog#{n}: all requirements ticked, moved from {board[4]!r} to {bu.DONE!r} and closed")
    return True


def sweep(token, dry_run=False):
    """
    Sweep all open backlog issues and close those that are complete.

    :param token: GitHub token with write access to the backlog repo.
    :param dry_run: When True, log what would happen but make no changes.
    :returns: Number of issues closed (or that would be closed in a dry run).
    """
    issues = list(bu.paged(f"repos/{bu.ORG}/backlog/issues?state=open&per_page=100", token))
    closed = sum(1 for issue in issues if close_if_done(issue, token, dry_run))
    verb = "would be" if dry_run else "were"
    print(f"sweep: {len(issues)} open issue(s) checked, {closed} {verb} closed")
    return closed


def main():
    token = os.environ["BOT_TOKEN"]
    dry_run = os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")
    sweep(token, dry_run)


if __name__ == "__main__":
    main()
