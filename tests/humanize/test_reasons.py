"""An author who has to look at a text again learns why."""

import pytest

from howlwriter.cli.main import main

EDITED = "```yaml\nresulting_text: The work takes eight weeks.\nchanges_made:\n  - Shorter.\n```"
REVIEW = """\
verdict: PASS_WITH_WARNINGS
differences:
  - {kind: FACT_CHANGE, description: The price is missing., severity: warning}
  - {kind: BENIGN_STYLE_CHANGE, description: The sentence is shorter., severity: info}
"""


@pytest.mark.parametrize("command", ["howl", "humanize"])
def test_the_report_names_what_changed(tmp_path, model, capsys, command):
    model(humanizer=EDITED, final_reviewer=REVIEW)
    source = tmp_path / "offer.md"
    source.write_text("The work costs $45,000 and takes eight weeks.", encoding="utf-8")

    main([command, str(source), "--out", str(tmp_path / "out.md")])

    report = capsys.readouterr().out
    assert "FLAGGED" in report and "NEEDS_REVIEW" in report
    assert '"45,000" appeared 1x in the original' in report and "    - The price is missing.\n" in report
    assert "The sentence is shorter." not in report
