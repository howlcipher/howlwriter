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
    assert "FLAGGED" in report and "STATUS: NEEDS_REVIEW\n  The meaning may have changed\n" in report
    assert '"$45,000" appeared 1x in the original' in report and "    - The price is missing.\n" in report
    assert "The sentence is shorter." not in report


TEXT = "The restore took 40 minutes. We tried it twice."
FASTER = """\
    - "40 minutes" appeared 1x in the original vs 0x in the revision. In: "The restore took 40 minutes."
    - "14 minutes" appears 1x in the revision vs 0x in the original. In: "The restore took 14 minutes."
"""


def _edit(text):
    return f"```yaml\nresulting_text: |\n  {text}\nchanges_made: []\n```"


@pytest.mark.parametrize("command", ["howl", "humanize"])
@pytest.mark.parametrize("edited, review, why", [
    (TEXT, "verdict: PASS_WITH_WARNINGS\ndifferences: []\nrationale: The first sentence sounds firmer.",
     "  The meaning may have changed\n    - The first sentence sounds firmer.\n"),
    (TEXT, "verdict: FAIL\ndifferences: []\nrationale: The second attempt is missing.",
     "  The meaning may have changed\n    - The second attempt is missing.\n"),
    (TEXT, "verdict: PASS_WITH_WARNINGS\ndifferences:\n"
           "  - {kind: BENIGN_STYLE_CHANGE, description: Shorter sentences., severity: info}",
     "  The meaning may have changed\n    - Shorter sentences.\n"),
    (TEXT, "verdict: PASS_WITH_WARNINGS\ndifferences: []",
     "  The meaning may have changed\n"
     "    - The review by claude says PASS_WITH_WARNINGS and gives no reason.\n"),
    (TEXT.replace("40", "14"), "verdict: PASS_WITH_WARNINGS\ndifferences: []\nrationale: It is faster now.",
     f"  The meaning may have changed\n{FASTER}    - It is faster now.\n"),
    (TEXT.replace("40", "14"), "verdict: PASS", f"  The meaning may have changed\n{FASTER}"),
    (TEXT.replace("tried it", "delve and delve into it"), "verdict: PASS\ndifferences: []",
     "  Banned words are left in the text\n    - delve\n"),
])
def test_the_status_comes_with_what_holds_the_text_back(
    tmp_path, model, capsys, command, edited, review, why
):
    model(humanizer=_edit(edited), final_reviewer=review)
    source = tmp_path / "text.md"
    source.write_text(TEXT, encoding="utf-8")

    assert main([command, str(source), "--out", str(tmp_path / "out.md")]) == 0

    assert capsys.readouterr().out.partition("STATUS: NEEDS_REVIEW\n")[2] == why


@pytest.mark.parametrize("command", ["howl", "humanize"])
@pytest.mark.parametrize("edited, ready", [
    (TEXT.replace("The restore took 40 minutes", "It took 40 minutes to finish the backup"), False),
    (TEXT, True),
])
def test_a_text_that_only_a_model_changed_is_not_ready(tmp_path, model, capsys, command, edited, ready):
    """The fixed rules find no change here, and the text was READY although nobody had compared it."""
    model(humanizer=_edit(edited), without="final_reviewer")
    source = tmp_path / "text.md"
    source.write_text(TEXT + "\n", encoding="utf-8")

    main([command, str(source), "--out", str(tmp_path / "out.md")])

    report = capsys.readouterr().out
    assert report.endswith("STATUS: READY\n") is ready
    assert ("STATUS: NEEDS_REVIEW\n  No second model checked what a model changed\n" in report) is not ready


@pytest.mark.parametrize("command", ["howl", "humanize"])
def test_a_review_by_the_writing_provider_is_called_weak(tmp_path, model, capsys, command):
    model(humanizer=_edit(TEXT), final_reviewer="verdict: PASS")
    source = tmp_path / "text.md"
    source.write_text(TEXT, encoding="utf-8")

    main([command, str(source), "--out", str(tmp_path / "out.md")])

    assert "  Semantic Review:     PASS (the provider that wrote the text, so a weak check)\n" in capsys.readouterr().out


@pytest.mark.parametrize("command", ["howl", "humanize"])
@pytest.mark.parametrize("remarks", [
    "", "\ndifferences:\n  - {kind: UNCERTAIN, description: The rhythm differs., severity: warning}",
])
def test_remarks_of_a_review_that_passed_hold_nothing_back(tmp_path, model, capsys, command, remarks):
    model(humanizer=_edit(TEXT), final_reviewer="verdict: PASS\nrationale: All is there." + remarks)
    source = tmp_path / "text.md"
    source.write_text(TEXT, encoding="utf-8")

    main([command, str(source), "--out", str(tmp_path / "out.md")])

    report = capsys.readouterr().out
    assert ("    - The rhythm differs.\n" in report) is bool(remarks) and "All is there." not in report
    assert report.endswith("STATUS: READY\n")
