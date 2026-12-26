"""Code, lists, line breaks and hashtags survive every command that writes a text.

Each command once wrote broken Python: the first line after an empty line had lost its indentation.
"""

import textwrap

import pytest

from howlwriter.cli.main import main
from tests.fakes.layout import LAYOUT

AS_YAML = textwrap.indent(LAYOUT, "  ")
EDITED = f"```yaml\nresulting_text: |\n{AS_YAML}\nchanges_made:\n  - None.\n```"
WRITTEN = f"```yaml\nbody_markdown: |\n{AS_YAML}\n```"
PASSED = "verdict: PASS\ndifferences: []\n"


@pytest.mark.parametrize("command", [
    "howl FILE --deterministic",
    "howl FILE --deterministic --mode linkedin",
    "howl FILE",
    "humanize FILE --deterministic --apply",
    "humanize FILE",
    "editor FILE",
    "writer Settings --mode documentation",
])
def test_a_text_comes_back_as_it_was(tmp_path, model, command):
    model(humanizer=EDITED, writer=WRITTEN, final_reviewer=PASSED)
    source, out = tmp_path / "setup.md", tmp_path / "out.md"
    source.write_text(LAYOUT, encoding="utf-8")

    assert main([*command.replace("FILE", str(source)).split(), "--out", str(out)]) == 0

    assert out.read_text(encoding="utf-8").rstrip("\n") == LAYOUT


def test_the_report_names_code_that_the_model_changed(tmp_path, model, capsys):
    model(humanizer=EDITED.replace("return data", "return None"), final_reviewer=PASSED)
    source = tmp_path / "setup.md"
    source.write_text(LAYOUT, encoding="utf-8")

    main(["humanize", str(source), "--out", str(tmp_path / "out.md")])

    assert 'The code block that begins with "def read(path):" was changed' in capsys.readouterr().out
