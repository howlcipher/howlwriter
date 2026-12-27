from pathlib import Path
import re

import pytest

import howlwriter
from howlwriter.config.defaults import default_config
from howlwriter.config.loader import ConfigLoader, apply_overrides
from howlwriter.config.schema import WITHOUT_EFFECT, HowlWriterConfig
from howlwriter.domain.modes import WritingMode


def test_defaults_survive_when_no_layers_set_a_field():
    config = ConfigLoader().load()
    assert config.citation_style == "apa7"
    assert any(bw.word == "delve" for bw in config.banned_words)


def test_mode_layer_overrides_defaults():
    config = ConfigLoader().load(mode=WritingMode.ACADEMIC)
    assert config.research_depth == "deep"
    assert config.fact_checking_strength == "high"


def test_project_override_does_not_clobber_mode_level_field():
    config = ConfigLoader().load(
        mode=WritingMode.ACADEMIC,
        request_overrides={"banned_words": ["jargon"]},
    )
    # citation_style came from the ACADEMIC mode layer and must survive
    # a later layer that only touches banned_words.
    assert config.citation_style == "apa7"
    assert [bw.word for bw in config.banned_words] == ["jargon"]


def test_request_overrides_win_over_all_prior_layers():
    config = ConfigLoader().load(
        mode=WritingMode.ACADEMIC,
        request_overrides={"citation_style": "mla"},
    )
    assert config.citation_style == "mla"


def test_banned_words_accepts_plain_strings_and_dicts_with_replacement():
    config = apply_overrides(
        default_config(),
        {"banned_words": ["delve", {"word": "utilize", "replacement": "use"}]},
    )
    words = {bw.word: bw.replacement for bw in config.banned_words}
    assert words == {"delve": None, "utilize": "use"}


def test_a_layer_does_not_change_the_config_below_it():
    below = default_config()
    above = apply_overrides(below, {"banned_words": ["jargon"]})
    above.banned_patterns.clear()

    assert below == default_config()


def test_apply_overrides_rejects_unknown_field():
    with pytest.raises(ValueError):
        apply_overrides(default_config(), {"not_a_real_field": True})


@pytest.fixture
def project(tmp_path):
    """Loads a project config with this text."""
    def load(text):
        path = tmp_path / "config.yaml"
        path.write_text(text, encoding="utf-8")
        return ConfigLoader().load(project_config_path=path)

    return load


@pytest.mark.parametrize("written, words", [
    ("banned_words: leverage", {"leverage": None}),
    ("banned_words:\n  word: leverage\n  replacement: use", {"leverage": "use"}),
    ("banned_words: [2024]", {"2024": None}),
    ("banned_words: []", {}),
])
def test_banned_words_are_read_as_they_are_meant(project, written, words):
    assert {word.word: word.replacement for word in project(written).banned_words} == words


@pytest.mark.parametrize("written", ["", "# banned_words: [leverage]\n", "banned_words:\n"])
def test_what_a_file_does_not_set_stays(project, written):
    assert project(written) == default_config()


@pytest.mark.parametrize("written, problem", [
    ("banned_words:\n  - {word: leverage, replace: use}",
     "unknown field banned_words.replace, known are word, replacement"),
    ("banned_phrases: [at the end]", "unknown field banned_phrases, known are voice_profile,"),
    ("banned_words: [leverage]\nbanned_words: [delve]", "banned_words stands in line 1 and again in line 2"),
    ("apply_safe_rewrites: perhaps", "apply_safe_rewrites: 'perhaps' is not true or false"),
    ("voice_examples: never", "voice_examples: 'never' is not auto or on or off"),
    # This could mean auto, or on, which shows own passages to remote models too.
    ("voice_examples: true", "voice_examples: True is not auto or on or off"),
    ("- leverage", "must be a mapping/dict, got list"),
])
def test_a_setting_that_cannot_be_followed_is_refused(project, written, problem):
    with pytest.raises(ValueError, match=re.escape(problem)) as error:
        project(written)

    assert "config.yaml" in str(error.value)


def test_a_setting_that_does_nothing_is_named(project, caplog):
    project("allowed_sources: [nist.gov]\nbanned_patterns: [engagement-bait, hashtag_spam]\n")

    assert "because nothing uses it yet: allowed_sources\n" in caplog.text
    assert "config.yaml: engagement-bait. The checks are not_x_but_y," in caplog.text


def test_settings_that_do_something_cause_no_remark(project, caplog):
    project("banned_words: [leverage]\nhumanization_strength: high\nvoice_examples: off\n")

    assert caplog.text == ""


def test_the_settings_without_effect_are_those_that_no_code_uses():
    package = Path(howlwriter.__file__).parent
    code = "\n".join(path.read_text(encoding="utf-8") for path in package.rglob("*.py")
                     if path.parent.name != "config")
    unused = [name for name in HowlWriterConfig.__dataclass_fields__
              if not re.search(rf"""config\.{name}\b|config, ["']{name}["']""", code)]

    assert sorted(unused) == sorted(WITHOUT_EFFECT)
