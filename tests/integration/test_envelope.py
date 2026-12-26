"""Recovering the draft from a writer reply whose YAML does not parse."""

from types import SimpleNamespace

import pytest

from howlwriter.integration.envelope import remarks, salvage, writer_envelope

# What a small local model returned: only the heading is indented under the
# block scalar, so the YAML fails and the raw reply used to become the draft.
BROKEN = """```yaml
body_markdown: |
  # Why Backups Matter

Backups protect against loss when a disk fails.

Test a restore now and then.
claims_made:
  - claim: "Backups protect against loss."
    source_id: ""
word_count_estimate: 14
warnings: []
```"""


def test_salvage_recovers_the_body_and_the_keys_that_parse():
    recovered = salvage(BROKEN)
    body = recovered["body_markdown"]
    assert body.startswith("# Why Backups Matter\n\nBackups protect")
    assert body.endswith("Test a restore now and then.")
    for envelope_text in ("body_markdown", "claims_made", "```", "word_count_estimate"):
        assert envelope_text not in body
    assert recovered["claims_made"] == [{"claim": "Backups protect against loss.", "source_id": ""}]
    assert recovered["word_count_estimate"] == 14


def test_salvage_keeps_fences_inside_the_body():
    reply = "```yaml\nbody_markdown: |\n  # Setup\n\n```bash\nmake\n```\n\nDone.\nwarnings: []\n```"
    assert salvage(reply)["body_markdown"] == "# Setup\n\n```bash\nmake\n```\n\nDone."


def test_salvage_keeps_the_body_when_the_tail_is_broken():
    reply = "body_markdown: |\n  Text.\nclaims_made:\n  - claim: \"unterminated\n"
    assert salvage(reply) == {"body_markdown": "Text."}


@pytest.mark.parametrize("broken", ["claims_made", "added_claims", "gaps", "warnings"])
def test_a_quotation_mark_breaks_only_its_own_list(broken):
    """The list became a part of the draft, or it looked as if the writer had added and noticed nothing."""
    lists = {
        "claims_made": '- claim: "The port is 22."\n    source_id: S001',
        "added_claims": '- claim: "The port is 22."\n    basis: known',
        "gaps": '- "The port is 22."',
        "warnings": '- "The port is 22."',
    }
    lists[broken] = lists[broken].replace("port", '"port"')
    said = {key: 'The "port" is 22.' if key == broken else "The port is 22." for key in lists}
    after = "\n".join(f"{key}:\n  {entries}" for key, entries in lists.items())

    found = salvage(f"```yaml\nbody_markdown: |\n  Text.\n\n  - A point.\n{after}\n```")

    assert found["body_markdown"] == "Text.\n\n- A point."
    assert [entry["claim"] for entry in found["added_claims"]] == [said["added_claims"]]
    assert (found["gaps"], found["warnings"]) == ([said["gaps"]], [said["warnings"]])
    assert ("claims_made" in found) == (broken != "claims_made")


def test_a_remark_with_a_colon_is_kept():
    """Without quotation marks YAML reads it as a mapping, and such a warning was dropped."""
    reply = {"warnings": [{"Release dates": "sources differ by a day"}, "Check the figures.", None], "gaps": "none"}
    assert remarks(reply, "warnings") == ["Release dates: sources differ by a day", "Check the figures."]
    assert remarks(reply, "gaps") == remarks(reply, "added_claims") == []


def test_salvage_leaves_plain_prose_to_the_caller():
    assert salvage("Just a paragraph of prose.") == {}


def test_writer_envelope_prefers_parsed_output_then_salvage_then_raw():
    parsed = SimpleNamespace(structured_output={"body_markdown": "Parsed."}, raw_output=BROKEN)
    assert writer_envelope(parsed)["body_markdown"] == "Parsed."

    unparsed = SimpleNamespace(structured_output=None, raw_output=BROKEN)
    assert writer_envelope(unparsed)["body_markdown"].startswith("# Why Backups Matter")

    prose = SimpleNamespace(structured_output={}, raw_output="```\nPlain draft.\n```")
    assert writer_envelope(prose) == {"body_markdown": "Plain draft."}


def test_salvage_keeps_a_mid_body_key_like_line():
    reply = (
        "```yaml\nbody_markdown: |\n  # Notes\n\nSet this up first.\nwarnings: none\n"
        "Then continue with the rest.\nclaims_made: []\nwarnings: []\n```"
    )
    recovered = salvage(reply)
    assert "warnings: none" in recovered["body_markdown"]
    assert recovered["body_markdown"].endswith("Then continue with the rest.")
    assert recovered["claims_made"] == []
    assert recovered["warnings"] == []


def test_salvage_keeps_nested_lists_and_code_in_the_broken_shape():
    reply = (
        "```yaml\nbody_markdown: |\n  # Steps\n\n- first\n  - nested item\n"
        "    deeper\n\n    indented code\nwarnings: []\n```"
    )
    body = salvage(reply)["body_markdown"]
    assert "\n  - nested item\n    deeper" in body
    assert "\n    indented code" in body
