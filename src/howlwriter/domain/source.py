"""Source and Evidence: first-class provenance objects.

Evidence is kept separate from Claim (not a field on it) so the provenance
graph in domain/provenance.py can answer questions in both directions:
"which sources support this claim" and "which claims does this source
support" without denormalizing data into either object.
"""

from __future__ import annotations

import enum
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from howlwriter.domain.reading import read_fields, say_unknown
from howlwriter.domain.serialization import DataClassSerializationMixin


class SourceType(enum.Enum):
    WEBSITE = "website"
    JOURNAL_ARTICLE = "journal_article"
    BOOK = "book"
    NEWS_ARTICLE = "news_article"
    REPORT = "report"
    DATASET = "dataset"
    INTERVIEW = "interview"
    OTHER = "other"


class SourceAuthority(str, enum.Enum):
    PRIMARY_LAW = "PRIMARY_LAW"          # Statutes, regulations, treaties (EUR-Lex, Congress.gov)
    GOVERNMENT = "GOVERNMENT"            # Regulatory agencies, official guidance (FTC, CISA, ENISA)
    STANDARD = "STANDARD"                # Standards bodies (NIST, ISO, IEEE, RFC)
    SCHOLARLY = "SCHOLARLY"              # Peer-reviewed papers, DOI records, arXiv
    VENDOR_PRIMARY = "VENDOR_PRIMARY"    # Official vendor documentation, CVEs, vendor advisories
    INDUSTRY = "INDUSTRY"                # Industry whitepapers, trade reports
    NEWS = "NEWS"                        # Reputable news organizations
    SECONDARY = "SECONDARY"              # Analysis, commentaries, reputable blogs
    COMMUNITY = "COMMUNITY"              # Forums, unofficial blogs
    UNKNOWN = "UNKNOWN"


# Source relevance to the assignment topic / query / outline.
RELEVANCE_DIRECT = "DIRECT"
RELEVANCE_SUPPORTING = "SUPPORTING"
RELEVANCE_TANGENTIAL = "TANGENTIAL"
RELEVANCE_IRRELEVANT = "IRRELEVANT"

# Where a source entered the evidence pool.
ORIGIN_ASSIGNMENT_MATERIALS = "assignment_materials"
ORIGIN_USER_SUPPLIED = "user_supplied"
ORIGIN_AUTOMATIC_RESEARCH = "automatic_research"

# Evidence depth actually retrieved for the source.
DEPTH_FULL_TEXT = "FULL_TEXT"
DEPTH_PARTIAL_TEXT = "PARTIAL_TEXT"
DEPTH_ABSTRACT = "ABSTRACT"
DEPTH_METADATA_ONLY = "METADATA_ONLY"
DEPTH_UNAVAILABLE = "UNAVAILABLE"
DEPTH_OTHER = "OTHER"


class FreshnessStatus(str, enum.Enum):
    CURRENT = "CURRENT"
    SUPERSEDED = "SUPERSEDED"
    HISTORICAL_REQUIRED = "HISTORICAL_REQUIRED"
    VERSION_UNKNOWN = "VERSION_UNKNOWN"


@dataclass
class SourceFreshness(DataClassSerializationMixin):
    retrieved_at: str | None = None
    published_at: str | None = None
    last_modified: str | None = None
    source_version: str | None = None
    superseded_by: str | None = None
    freshness_status: FreshnessStatus = FreshnessStatus.VERSION_UNKNOWN
    intentional_historical_notes: str | None = None
    authority_family: str | None = None
    document_identifier: str | None = None
    intentional_historical_use: bool = False

    @classmethod
    def from_dict(cls, data: dict) -> SourceFreshness:
        data = dict(data)
        if "freshness_status" in data and isinstance(data["freshness_status"], str):
            try:
                data["freshness_status"] = FreshnessStatus(data["freshness_status"])
            except ValueError:
                data["freshness_status"] = FreshnessStatus.VERSION_UNKNOWN
        return super().from_dict(data)


@dataclass
class Source(DataClassSerializationMixin):
    id: str
    title: str
    authors: list[str]
    publisher: str | None = None
    publication_date: date | None = None
    url: str | None = None
    doi: str | None = None
    access_date: date | None = None
    source_type: SourceType = SourceType.OTHER
    retrieved_text: str | None = None
    reliability_notes: str = ""
    # Source-relevance classification assigned during research.
    relevance: str = RELEVANCE_DIRECT
    # Explicit evidence depth, independent of the free-text field.
    evidence_depth: str = DEPTH_OTHER
    freshness: SourceFreshness = field(default_factory=SourceFreshness)
    authority: SourceAuthority = SourceAuthority.UNKNOWN
    # Where this source came from. None means "not recorded" (legacy files).
    # See ORIGIN_* constants: assignment materials, user-supplied sources file,
    # or automatic external research. Origin never changes how a source is
    # vetted; it only makes the provenance of the evidence pool inspectable.
    origin: str | None = None
    # Stable id of the material-ledger entry and content hash, for local files.
    material_id: str | None = None
    content_sha256: str | None = None
    # Where an article appeared: journal (or other container), volume, issue, pages.
    container_title: str | None = None
    volume: str | None = None
    issue: str | None = None
    pages: str | None = None

    @property
    def was_accessed(self) -> bool:
        """True only if this source was actually retrieved, not just cited by id."""
        return self.retrieved_text is not None or self.access_date is not None

    @property
    def is_usable(self) -> bool:
        """A source is usable for an assignment if it is relevant enough.

        Usability counts toward the minimum source requirement. Depth is a
        separate check: a usable source whose evidence is metadata-only can
        support only metadata facts, not arbitrary technical claims.
        """
        return self.relevance in (RELEVANCE_DIRECT, RELEVANCE_SUPPORTING)

    @property
    def is_primary_authority(self) -> bool:
        """True if the source is from a primary legal, standard, scholarly, or vendor authority."""
        return self.authority in (
            SourceAuthority.PRIMARY_LAW,
            SourceAuthority.GOVERNMENT,
            SourceAuthority.STANDARD,
            SourceAuthority.SCHOLARLY,
            SourceAuthority.VENDOR_PRIMARY,
        )

    @property
    def is_substantive_evidence(self) -> bool:
        """True only if the source has some real retrieved text beyond metadata,
        and the evidence depth is not metadata-only or unavailable."""
        text = (self.retrieved_text or "").strip()
        if not text:
            return False
        if self.evidence_depth in (DEPTH_METADATA_ONLY, DEPTH_UNAVAILABLE):
            return False
        return self.evidence_depth in (DEPTH_FULL_TEXT, DEPTH_PARTIAL_TEXT, DEPTH_ABSTRACT, DEPTH_OTHER)


@dataclass
class Evidence(DataClassSerializationMixin):
    id: str
    source_id: str
    claim_id: str
    snippet: str
    supports: bool
    notes: str = ""


def title_as_text(publisher: str | None, title: str) -> str:
    """What stands in place of a text when a database gave only the entry of a work."""
    return f"Published academic work by {publisher or 'author'}: {title}"


def _recorded_date(value: object) -> date | None:
    """A date. A year or a month alone is stored as its first day, as research does."""
    text = str(value or "").strip()
    if re.fullmatch(r"\d{4}(-\d{2})?", text):
        text += "-01" if "-" in text else "-01-01"
    return date.fromisoformat(text) if text else None


def _read_source(data: dict) -> tuple[Source, list[str]]:
    """A source from an entry of a file, and the fields there that HowlWriter does not know."""
    if not isinstance(data, dict):
        raise ValueError(f"A source needs fields such as id and title, and this is none: {data!r:.80}")
    authors = data.get("authors") or []
    if isinstance(authors, str):
        authors = [name.strip() for name in authors.split(";")]
    read = read_fields({**data, "title": data.get("title") or "", "authors": authors}, Source)
    entry, problems = read.fields, read.unusable
    kinds = ", ".join(kind.value for kind in SourceType)
    if not entry.get("id"):
        raise ValueError(f"A source has no id: {entry['title'] or 'it has no title either'}")
    for name, parse, meant in (
        ("publication_date", _recorded_date, "a date such as 2024, 2024-05 or 2024-05-01"),
        ("access_date", _recorded_date, "a date such as 2024-05-01"),
        ("source_type", lambda kind: SourceType(kind or "other"), kinds),
    ):
        try:
            entry[name] = parse(entry.get(name))
        except ValueError:
            problems.append(f"{name}: {entry[name]!r} is not {meant}")
    if problems:
        raise ValueError(f"Source {entry['id']}: {'; '.join(problems)}")
    entry["authors"] = [name for name in entry["authors"] if name]
    if entry.get("freshness"):
        entry["freshness"] = SourceFreshness.from_dict(entry["freshness"])
    if entry.get("authority"):
        try:
            entry["authority"] = SourceAuthority(entry["authority"])
        except ValueError:
            entry["authority"] = SourceAuthority.UNKNOWN
    source = Source.from_dict(entry)
    # Older files do not record how much of a work was read, and a title is no evidence.
    if not entry.get("evidence_depth") and source.retrieved_text == title_as_text(source.publisher, source.title):
        source.evidence_depth = DEPTH_METADATA_ONLY
    return source, read.unknown


def source_from_dict(entry: dict) -> Source:
    """Builds a Source from an entry of a source file."""
    return _read_source(entry)[0]


def read_sources(data: Any) -> list[Source]:
    """The sources in the content of a source file: a list, or `sources` with one.

    Every command that reads such a file uses this. What HowlWriter does not know there is named: without
    its date a source fits no citation with a year, and nobody would know why.
    """
    entries = data.get("sources") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        raise ValueError("a source file is a JSON list of sources, or has the field sources with one")
    sources, unknown = [], {}
    for entry in entries:
        source, problems = _read_source(entry)
        sources.append(source)
        for problem in problems:
            unknown.setdefault(problem, []).append(source.id)
    say_unknown(unknown)
    return sources
