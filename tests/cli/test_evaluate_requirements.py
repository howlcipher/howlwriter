"""`evaluate --compare --requirements`: what is not checked does not look like a requirement that is met."""

import json

import pytest

from howlwriter.cli.main import main

TEXT = "The tide turns twice a day.\n\nFishers plan around it.\n"


@pytest.fixture
def evaluate(tmp_path, capsys):
    def run(requirements: str):
        (tmp_path / "text.md").write_text(TEXT, encoding="utf-8")
        (tmp_path / "wanted.yaml").write_text(requirements, encoding="utf-8")
        text, wanted = str(tmp_path / "text.md"), str(tmp_path / "wanted.yaml")
        code = main(["evaluate", text, "--compare", text, "--requirements", wanted, "--json"])
        return code, capsys.readouterr()

    return run


@pytest.mark.parametrize("wanted, problems", [
    ("max_words: 5", ["10 words exceeds the maximum of 5"]),
    ("required_terms: harbour", ["required term missing: harbour"]),
    ("required_sections:\n  - Results: tides", ["required section missing: Results: tides"]),
    ("min_words: 5\nrequired_terms: [tide]", []),
])
def test_what_is_wanted_is_checked(evaluate, wanted, problems):
    code, said = evaluate(wanted)
    report = json.loads(said.out)

    assert report["requirements"] == {"status": "FAIL" if problems else "PASS", "problems": problems}
    assert code == (3 if problems else 0)


@pytest.mark.parametrize("wanted, problem", [
    ("maximum_words: 5", "unknown field maximum_words, known are min_words, max_words, required_terms"),
    ("max_words: five", "max_words: 'five' is not a whole number"),
    ("", "requirements must be a mapping"),
])
def test_what_cannot_be_checked_is_refused(evaluate, wanted, problem):
    code, said = evaluate(wanted)

    assert (code, said.out) == (1, "")
    assert problem in said.err
