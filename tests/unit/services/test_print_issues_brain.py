import pytest

from agent_notes.domain.diagnostics import Issue
from agent_notes.services.diagnostics._display import print_issues


@pytest.mark.parametrize("issue_type,fix", [
    ("missing_hook", "agent-notes install"),
    ("missing_brain", "agent-notes config memory"),
    ("brain_path", "agent-notes config memory"),
    ("brain_index", "agent-notes brain reindex"),
])
def test_each_brain_issue_prints_its_message_and_the_command_that_fixes_it(capsys, issue_type, fix):
    assert print_issues([Issue(issue_type, "/some/file", "the specific message")]) is False
    out = capsys.readouterr().out
    assert "the specific message" in out and "/some/file" in out and fix in out


def test_an_unknown_issue_type_is_still_printed(capsys):
    print_issues([Issue("something_new", "/f", "details here")])
    out = capsys.readouterr().out
    assert "something_new" in out and "details here" in out
