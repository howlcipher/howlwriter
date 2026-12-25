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


def _recorded_date(value: object) -> date | None:
    """A date. A year or a month alone is stored as its first day, as research does."""
    text = str(value or "").strip()
    if re.fullmatch(r"\d{4}(-\d{2})?", text):
        text += "-01" if "-" in text else "-01-01"
    return date.fromisoformat(text) if text else None


def source_from_dict(entry: dict) -> Source:
    """Builds a Source from a plain JSON-decoded dict, parsing its date
    fields. Shared by every CLI command that reads a sources.json file, so
    the parsing rules live in exactly one place."""
    entry = dict(entry)
    for name in ("id", "title", "publisher", "url", "doi", "container_title", "volume", "issue", "pages"):
        if isinstance(entry.get(name), (int, float)):
            entry[name] = str(entry[name])
    entry["title"] = entry.get("title") or ""
    if not entry.get("id"):
        raise ValueError(f"A source has no id: {entry['title'] or 'it has no title either'}")
    authors = entry.get("authors") or []
    entry["authors"] = [str(a) for a in ([authors] if isinstance(authors, str) else authors) if a]
    for name in ("publication_date", "access_date"):
        entry[name] = _recorded_date(entry.get(name))
    if entry.get("source_type"):
        entry["source_type"] = SourceType(entry["source_type"])
    if entry.get("freshness") and isinstance(entry["freshness"], dict):
        f_data = dict(entry["freshness"])
        entry["freshness"] = SourceFreshness.from_dict(f_data)
    if entry.get("authority"):
        if isinstance(entry["authority"], str):
            try:
                entry["authority"] = SourceAuthority(entry["authority"])
            except ValueError:
                entry["authority"] = SourceAuthority.UNKNOWN
    return Source.from_dict(entry)
