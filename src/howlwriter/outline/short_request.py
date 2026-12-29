"""A short request: which kind of text it names, and which voice fits without anybody asking for one.

Whoever sends one sentence should not have to name a voice profile as well. The profile is chosen here, and
what a remote model learns from it is limited to measured traits.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from howlwriter.config.defaults import default_config
from howlwriter.domain.modes import WritingMode
from howlwriter.domain.outline import GenerationFreedom, Outline
from howlwriter.domain.voice import TraitValue, VoiceProfile
from howlwriter.voice.application import render_profile
from howlwriter.voice.realization import derive_structural_realization
from howlwriter.voice.selection import apply_selection, require_loaded

#: The word for the text itself, most specific first. "Explain email encryption" asks for no email, so the
#: word counts only as the object of the request: at its start, or after a verb such as "write".
_KINDS = [
    (WritingMode.LINKEDIN, r"linkedin (?:post|update|article)|social(?: media)? post|post for linkedin"),
    (WritingMode.EMAIL, r"e-?mail"),
    (WritingMode.DOCUMENTATION, r"runbook|readme|sop|standard operating procedure|user guide"
                                r"|how-?to(?: guide)?"
                                r"|manual|release notes?|documentation"),
    (WritingMode.PROFESSIONAL, r"memo|report|proposal|risk assessment|cover letter|executive summary"),
    (WritingMode.ACADEMIC, r"essay|term paper|research paper|literature review|thesis"),
    (WritingMode.ARTICLE, r"article|blog post"),
]
_ASKS = (
    r"(?:^(?:(?:an?|the|my|our|short|brief|concise|quick|friendly|formal|new)\s+)*"
    r"|\b(?:write|draft|create|prepare|compose|need|want|make)\s+"
    r"(?:(?!(?:of|about|on|for|to|with|and|why|how|that)\b)[\w'-]+\s+){0,4}?)"
)


def kind_of(request: str) -> WritingMode | None:
    """The kind of text that the request asks for in so many words, else None."""
    found = [
        (match.end(), order, mode) for order, (mode, words) in enumerate(_KINDS)
        if (match := re.search(rf"{_ASKS}(?:{words})\b", request.strip(), re.IGNORECASE))
    ]
    return min(found)[2] if found else None


@dataclass
class RequestVoice:
    """What the writer is told about the author's voice, and why."""

    block: str = ""
    name: str | None = None
    reason: str = ""

    def to_dict(self) -> dict:
        return {"used": bool(self.block), "name": self.name if self.block else None, "reason": self.reason}


def measured_only(profile: VoiceProfile) -> VoiceProfile:
    """The profile without its name and without anything that a person wrote or that comes from messages.

    What was learned from messages is attached to a loaded profile and not a field, so the copy lacks it.
    """
    return replace(
        profile, profile_name="", overrides=None,
        traits=_not_from_a_person(profile.traits),
        contexts={name: replace(context, traits=_not_from_a_person(context.traits))
                  for name, context in profile.contexts.items()},
    )


def _not_from_a_person(traits: dict[str, TraitValue]) -> dict[str, TraitValue]:
    return {name: trait for name, trait in traits.items() if trait.source != "user"}


def voice_for(
    outline: Outline, mode: WritingMode | None, *, local: bool, voice: str | None = None,
) -> RequestVoice:
    """The named voice, else the one of the preferred identity for this kind of text, else none.

    A named voice that cannot be used is an error. One that was only looked for is not.
    """
    from howlwriter.evaluation.personal import load_preferences
    from howlwriter.humanize.rewriter import _load_voice_profile

    config = default_config()
    if voice:
        selection = apply_selection(config, voice=voice)
    elif not load_preferences().get("preferred_identity"):
        return RequestVoice(reason="no preferred_identity is set")
    elif mode is None:
        return RequestVoice(reason="the request names no kind of text, so no voice profile was chosen")
    else:
        selection = apply_selection(config, auto_voice=True, allow_generic=True, mode=mode.value)
    profile = _load_voice_profile(config.voice_profile)
    require_loaded(config, profile)
    if profile is None:
        return RequestVoice(reason=selection.reason)
    summary = profile.corpus_summary
    if not voice and summary is not None and summary.sufficiency == "insufficient":
        return RequestVoice(reason=f"'{selection.applied}' rests on too few texts; --voice uses it anyway")
    if not local:
        if not profile.is_corpus_built:
            reason = "the profile was written by hand and may quote its author: no remote model gets it"
            return RequestVoice(reason=reason)
        profile = measured_only(profile)
    realization = derive_structural_realization(
        profile=profile, mode=mode, outline=outline, target_words=outline.target_words,
        input_text=outline.topic, freedom=GenerationFreedom.HIGH)
    block = render_profile(profile, mode, realization=realization)
    return RequestVoice(block, selection.applied, selection.reason)
