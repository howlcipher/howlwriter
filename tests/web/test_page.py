"""The page in a real browser, with a stand-in for the model."""

from datetime import date
import socket
import threading

from howlplane.control_plane.role_binding import RoleBindingRegistry
import pytest
import uvicorn

from howlwriter.domain.source import Source
from howlwriter.integration.howlplane_bridge import HowlPlaneWritingBridge, set_howlplane_bridge
from howlwriter.web.app import create_app
from howlwriter.web.routes import academic

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

DRAFT = "The pilot runs for 90 days. It has a fixed price."
EDITED = "The pilot runs for 60 days. Its price is fixed."
ANSWER = f"""```yaml
resulting_text: |
  {EDITED}
changes_made:
  - Shortened the second sentence.
warnings:
  - The start date is missing.
```"""
REVIEW = """verdict: FAIL
differences:
  - kind: FACT_CHANGED
    severity: error
    description: The length of the pilot changed from 90 to 60 days.
"""


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def page(browser):
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(port=port), log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]})
    thread.start()
    page = browser.new_page()
    page.goto(f"http://127.0.0.1:{port}/")
    yield page
    page.close()
    server.should_exit = True
    thread.join()


def _write(page, text):
    editor = page.locator("textarea")
    editor.fill(text)
    return editor


@pytest.mark.parametrize("button", ["[HUMANIZE]", "[HOWL IT]"])
def test_the_author_sees_what_was_found_before_the_text_changes(page, model, button):
    stand_in = model(humanizer=ANSWER, final_reviewer=REVIEW)
    editor = _write(page, DRAFT)
    page.get_by_label("WHAT TO CHANGE").fill("Shorten the second sentence.")
    page.get_by_role("button", name=button).click()

    points = page.get_by_test_id("points-to-check")
    expect(points).to_contain_text("The length of the pilot changed from 90 to 60 days.")
    expect(points).to_contain_text("The start date is missing.")
    expect(editor).to_have_value(DRAFT)
    assert stand_in.roles == ["humanizer", "final_reviewer"]
    assert all("Shorten the second sentence." in str(vars(request)) for request in stand_in.requests)

    page.get_by_role("button", name="ACCEPT").click()
    readiness = page.get_by_test_id("readiness")
    expect(editor).to_have_value(EDITED)
    expect(readiness).to_contain_text("NEEDS_REVIEW")
    expect(readiness).to_contain_text("compared by claude, which also wrote the new one")

    editor.press_sequentially(" It starts in May.")
    expect(readiness).to_have_count(0)


@pytest.mark.parametrize("button", ["[HUMANIZE]", "[HOWL IT]"])
def test_a_failed_review_is_not_shown_as_a_review(page, model, button):
    model(humanizer=ANSWER)
    _write(page, DRAFT)
    page.get_by_role("button", name=button).click()

    points = page.get_by_test_id("points-to-check")
    expect(points).to_contain_text("The review of the meaning by claude failed")
    expect(page.get_by_text("REVIEW BY A MODEL: NONE")).to_be_visible()
    expect(page.get_by_text("No model compared the two texts.")).to_be_visible()


@pytest.mark.parametrize("button", ["[HUMANIZE]", "[HOWL IT]"])
def test_without_a_model_the_page_says_that_none_compared_the_texts(page, button):
    set_howlplane_bridge(HowlPlaneWritingBridge(registry=RoleBindingRegistry()))
    _write(page, DRAFT)
    page.get_by_role("button", name=button).click()
    page.get_by_role("button", name="[CONTINUE WITHOUT A MODEL]").click()

    expect(page.get_by_text("REVIEW BY A MODEL: NONE")).to_be_visible()
    expect(page.get_by_text("No model compared the two texts.")).to_be_visible()
    expect(page.get_by_text("Nothing was changed.")).to_be_visible()


def test_style_findings_are_shown_before_the_text_is_accepted(page, model):
    claim = "The new cache cut the costs by 40 percent."
    answer = f"```yaml\nresulting_text: {claim}\nchanges_made: []\n```"
    model(humanizer=answer, final_reviewer="verdict: PASS")
    _write(page, "The new cache cut costs by 40 percent.")
    page.get_by_role("button", name="[HOWL IT]").click()
    page.get_by_text("LINT AND RED PEN FINDINGS IN THE EDITED TEXT (1)").click()

    expect(page.get_by_text(f'"{claim}" Unverified claim stated without a hedge')).to_be_visible()


def test_a_style_check_does_not_claim_that_the_meaning_was_checked(page):
    _write(page, "The team tested the pump.")
    page.get_by_role("button", name="[LINT]").click()

    readiness = page.get_by_test_id("readiness")
    expect(readiness).to_contain_text("STYLE CHECK: NO FINDINGS")
    expect(readiness).to_contain_text("Only the style was checked.")


def test_red_pen_shows_a_claim_without_a_source(page):
    _write(page, "The new cache cut the costs by 40 percent.")
    page.get_by_role("button", name="[RED PEN]").click()

    expect(page.get_by_text("Unverified claim stated without a hedge or a source.")).to_be_visible()


def test_a_paper_that_is_not_ready_says_why(page, model, monkeypatch):
    """A paper with a failed consistency review was once "NEEDS_REVIEW" without any reason."""
    text = "A plan that nobody tried out is a guess (Lee, 2024)."
    source = Source("S001", "Restores in practice", ["Lee, Ana"], publication_date=date(2024, 5, 1),
                    retrieved_text="A plan that nobody tried out is a guess.")
    model(writer=f"```yaml\nbody_markdown: |\n  {text}\n```",
          humanizer=f"```yaml\nresulting_text: |\n  {text}\nchanges_made: []\n```",
          final_reviewer=["verdict: PASS", "verdict: FAIL\nfindings:\n  - kind: LABEL_MISMATCH\n"
                          "    severity: blocker\n    description: Step two comes before step one.\n"])
    run = academic.run_academic_pipeline
    monkeypatch.setattr(academic, "run_academic_pipeline", lambda **options: run(**{
        **options, "existing_sources": [source], "verify_sources": False, "assignment": {
            "topic": "Restores", "target_words": 10, "source_requirements": {"minimum_sources": 1}}}))
    page.get_by_role("button", name="ACADEMIC").click()
    page.get_by_role("button", name="[START ACADEMIC PAPER PIPELINE]").click()

    reasons = page.get_by_test_id("review-reasons")
    expect(reasons).to_contain_text("WHY IT IS NOT READY (1)")
    expect(reasons).to_contain_text("The review of the consistency did not pass")
    expect(reasons).to_contain_text("Step two comes before step one.")
    expect(page.get_by_text("STATUS: NEEDS_REVIEW")).to_be_visible()
    expect(page.get_by_text("SOURCES: 1 CITED / 1 REQUIRED")).to_be_visible()


def test_a_failed_step_says_why_and_keeps_the_text(page, model):
    model()
    editor = _write(page, DRAFT)
    # Answered at once: a dialog that opens before the click is over holds the click up.
    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_event("dialog") as shown:
        page.get_by_role("button", name="[HUMANIZE]").click()

    assert "Provider timed out after 300s" in shown.value.message
    expect(editor).to_have_value(DRAFT)
