"""Bibliographic verification: does a citation's metadata match authoritative records?

A DOI that resolves does not show that the formatted citation is right. This
module compares a Source's author, year, edition and title against one or more
canonical records and reports an explicit state. It is orthogonal to claim
support: VERIFIED says the bibliographic data matches, never that the source
backs any claim.

Records come from providers. A "publisher" record (the issuing body's own page
or document) outranks a "registry" record (Crossref, DataCite), because
registries are often thin or lag behind the publisher: Crossref can list an
organization where the document names eight people, or date a revision by its
update year. When records disagree with each other on a field the citation
depends on, the answer is NEEDS_REVIEW unless the citation matches the
higher-authority record, in which case the conflict is reported as a note.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import enum
import json
from pathlib import Path
import re
import unicodedata
from typing import Any, Protocol

from howlwriter.citations.common import _ORG_WORDS, _is_organizational, plain_letters
from howlwriter.domain.reading import read_fields, say_unknown
from howlwriter.domain.serialization import DataClassSerializationMixin
from howlwriter.domain.source import Source
from howlwriter.research.integrity import (
    SourceIntegrityVerifier,
    SSRFSecurityError,
    _compute_string_similarity,
    _normalize_title,
    crossref_titles,
    crossref_works_url,
    datacite_attributes,
    datacite_titles,
    datacite_works_url,
    normalize_doi,
)


class CitationState(str, enum.Enum):
    VERIFIED = "VERIFIED"
    MISMATCH = "MISMATCH"
    INCOMPLETE = "INCOMPLETE"
    UNVERIFIABLE = "UNVERIFIABLE"
    NEEDS_REVIEW = "NEEDS_REVIEW"


AUTHORITY_PUBLISHER = "publisher"
AUTHORITY_REGISTRY = "registry"
_AUTHORITY_RANK = {AUTHORITY_PUBLISHER: 2, AUTHORITY_REGISTRY: 1}

TITLE_MATCH_THRESHOLD = 0.85

# Finding codes.
AUTHOR_MISMATCH = "CITATION_AUTHOR_MISMATCH"
AUTHOR_TYPE_MISMATCH = "CITATION_AUTHOR_TYPE_MISMATCH"
YEAR_MISMATCH = "CITATION_YEAR_MISMATCH"
EDITION_MISMATCH = "CITATION_EDITION_MISMATCH"
TITLE_MISMATCH = "CITATION_TITLE_MISMATCH"
DOI_MISMATCH = "CITATION_DOI_MISMATCH"
RECORDS_CONFLICT = "CITATION_RECORDS_CONFLICT"
METADATA_MISSING = "CITATION_METADATA_MISSING"
PROVIDER_UNAVAILABLE = "CITATION_PROVIDER_UNAVAILABLE"
NO_RECORD = "CITATION_NO_AUTHORITATIVE_RECORD"
RECORD_THIN = "CITATION_RECORD_INCOMPLETE"
IDENTIFIER_MISMATCH = "CITATION_IDENTIFIER_MISMATCH"
AUTHOR_SCRIPT = "CITATION_AUTHOR_SCRIPT"
YEAR_UNCERTAIN = "CITATION_YEAR_UNCERTAIN"
SOURCE_WITHDRAWN = "CITATION_SOURCE_WITHDRAWN"
SOURCE_SUPERSEDED = "CITATION_SOURCE_SUPERSEDED"
EDITION_NOT_STATED = "CITATION_EDITION_NOT_STATED"


@dataclass
class CanonicalAuthor(DataClassSerializationMixin):
    family: str = ""
    given: str = ""
    organization: str = ""

    @property
    def is_organization(self) -> bool:
        return bool(self.organization) and not self.family


@dataclass
class CanonicalRecord(DataClassSerializationMixin):
    """Bibliographic metadata as an authority states it."""

    provider: str
    authority: str = AUTHORITY_REGISTRY
    title: str = ""
    authors: list[CanonicalAuthor] = field(default_factory=list)
    year: int | None = None
    # Where the year comes from: "cite_as" (the publisher's own how-to-cite statement),
    # "cover" (a date printed on the document), "registry" (a DOI registry deposit).
    # Only a cite_as year can settle a disagreement between records.
    year_source: str = ""
    edition: str = ""
    version: str = ""  # a release number, e.g. of software or a data set
    # Further titles a citation may give: other languages, alternative forms, with subtitle.
    other_titles: list[str] = field(default_factory=list)
    identifier: str = ""  # the publisher's own identifier, e.g. a report number
    doi: str = ""
    url: str = ""
    # Distinct dated events, never merged into one "date": published, revised,
    # updated, withdrawn (ISO dates or years as the authority states them).
    dates: dict[str, str] = field(default_factory=dict)
    status: str = ""  # current | superseded | withdrawn | ""
    note: str = ""

    @property
    def author_kind(self) -> str:
        if not self.authors:
            return "unknown"
        return "organization" if all(a.is_organization for a in self.authors) else "individual"


@dataclass
class CitationFinding(DataClassSerializationMixin):
    code: str
    field: str
    message: str
    severity: str = "warning"  # "error" | "warning" | "info"
    provider: str = ""


@dataclass
class CitationVerification(DataClassSerializationMixin):
    source_id: str
    title: str
    state: CitationState
    findings: list[CitationFinding] = field(default_factory=list)
    records: list[CanonicalRecord] = field(default_factory=list)
    # field -> {"value": ..., "provider": ..., "authority": ..., "basis": ...}: where each
    # resolved bibliographic value came from, so a reader can see why a year was accepted.
    resolved: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_summary(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "title": self.title,
            "state": self.state.value,
            "providers": [r.provider for r in self.records],
            "resolved": self.resolved,
            "findings": [
                {"code": f.code, "field": f.field, "severity": f.severity, "message": f.message}
                for f in self.findings
            ],
        }


class ProviderUnavailable(Exception):
    """A provider could not be reached. Never evidence that a citation is wrong."""


class RecordProvider(Protocol):
    name: str

    def fetch(self, source: Source) -> CanonicalRecord | None:
        """Return the record for this source, None if the provider has none.

        Raise ProviderUnavailable if the lookup could not be completed.
        """


# ---------------------------------------------------------------- helpers


def _is_latin(text: str) -> bool:
    """Whether every letter of a name is Latin. Modifier marks such as an apostrophe aside."""
    return all(unicodedata.name(char, "").startswith("LATIN")
               for char in unicodedata.normalize("NFKC", text)
               if unicodedata.category(char) in ("Lu", "Ll", "Lt", "Lo"))


def _surname_key(name: str) -> str:
    """Latin names compare without accents and punctuation; names in other scripts as they are."""
    if _is_latin(name):
        folded = re.sub(r"[^a-z]", "", plain_letters(name))
        if folded:
            return folded
    return "".join(char for char in unicodedata.normalize("NFKC", name).casefold()
                   if unicodedata.category(char)[0] in "LMN")


def _source_authors(source: Source) -> list[CanonicalAuthor]:
    """Parse Source.authors into individual or organizational authors.

    Organizations are recognised by the same rules the APA formatter uses to leave them
    uninverted. "Family, G." and "Given Family" are people.
    """
    return [_parse_author(raw.strip()) for raw in source.authors if raw.strip()]


def _parse_author(name: str) -> CanonicalAuthor:
    if _is_organizational(name) or any(t.strip('()[]{}:;,"\'').lower() in _ORG_WORDS for t in name.split()):
        return CanonicalAuthor(organization=name)
    if "," in name:
        family, _, given = name.partition(",")
        return CanonicalAuthor(family=family.strip(), given=given.strip())
    tokens = name.split()
    if len(tokens) == 1 or len(tokens) > 4:
        return CanonicalAuthor(organization=name)
    return CanonicalAuthor(family=tokens[-1], given=" ".join(tokens[:-1]))


def _initial(given: str) -> str:
    for char in unicodedata.normalize("NFKC", given).casefold():
        if unicodedata.category(char).startswith("L"):
            return plain_letters(char)[:1]
    return ""


def _org_tokens(name: str) -> frozenset[str]:
    return frozenset(_normalize_title(name).split())


def _same_organization(a: str, b: str) -> bool:
    """Token overlap, not substring: "Institute" is not "National Institute of Standards"."""
    ta, tb = _org_tokens(a), _org_tokens(b)
    return bool(ta and tb) and len(ta & tb) / len(ta | tb) >= 0.75


_ORDINAL_WORDS = {w: i for i, w in enumerate(
    ('first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth'), 1)}


def edition_tokens(*texts: str, doi: str = "") -> set[str]:
    """Edition markers in titles and identifiers, e.g. {"rev1", "update1", "1.0"}.

    Dotted versions are read from titles only; a DOI prefix such as 10.6028 is
    not a version, so DOIs contribute revision and update markers alone.
    """
    tokens: set[str] = set()
    for text in texts:
        if not text:
            continue
        for rev in re.finditer(r"\brev(?:ision|\.)?\s*(\d+)", text, re.IGNORECASE):
            tokens.add("rev" + rev.group(1))
        for upd in re.finditer(r"\bupdate\s*(\d+)", text, re.IGNORECASE):
            tokens.add("update" + upd.group(1))
        for ver in re.finditer(r"\b(\d+\.\d+(?:\.\d+)*)\b", text):
            tokens.add(ver.group(1))
        for ordinal in re.finditer(r"\b(\d+)(?:st|nd|rd|th)\s+ed(?:ition|\.)?", text, re.IGNORECASE):
            tokens.add("ed" + ordinal.group(1))
        for word in re.finditer(r"\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\s+ed(?:ition|\.)?",
                                text, re.IGNORECASE):
            tokens.add("ed" + str(_ORDINAL_WORDS[word.group(1).lower()]))
    if doi:
        for rev in re.finditer(r"(?<=\d)r(\d+)(?![\d.])", doi, re.IGNORECASE):
            tokens.add("rev" + rev.group(1))
        for upd in re.finditer(r"upd(\d+)", doi, re.IGNORECASE):
            tokens.add("update" + upd.group(1))
    return tokens


def _source_year(source: Source) -> int | None:
    return source.publication_date.year if source.publication_date else None


def _source_edition_tokens(source: Source) -> set[str]:
    return edition_tokens(source.title, source.freshness.source_version or "", doi=source.doi or "")


# ------------------------------------------------------------- comparison


def _norm_identifier(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def _strip_designator(title: str) -> str:
    """Drop a trailing parenthetical such as a report number: "(NIST SP 800-161 Rev. 1)"."""
    stripped = re.sub(r"\s*\([^()]*\)\s*$", "", title).strip()
    return stripped or title


def _title_similarity(cited: str, recorded: str) -> float:
    """Best similarity over the titles with and without a trailing designator.

    APA appends the report number to a title in parentheses; a record usually
    carries the bare title, so a designator must not count as a mismatch.
    """
    return max(
        _compute_string_similarity(_normalize_title(a), _normalize_title(b))
        for a in {cited, _strip_designator(cited)}
        for b in {recorded, _strip_designator(recorded)}
    )


def _scripts_differ(cited: CanonicalAuthor, recorded: CanonicalAuthor) -> bool:
    if _is_latin(cited.organization or cited.family) != _is_latin(recorded.organization or recorded.family):
        return True
    return bool(cited.given and recorded.given) and _is_latin(cited.given) != _is_latin(recorded.given)


def _same_author(cited: CanonicalAuthor, recorded: CanonicalAuthor) -> bool:
    if cited.is_organization or recorded.is_organization:
        return _same_organization(cited.organization, recorded.organization)
    initials = _initial(cited.given), _initial(recorded.given)
    return (_surname_key(cited.family) == _surname_key(recorded.family)
            and (not all(initials) or initials[0] == initials[1]))


def _in_parts(cited: CanonicalAuthor, recorded: CanonicalAuthor) -> CanonicalAuthor:
    """A person's name in one piece, as Chinese names are written, in the parts of the record."""
    whole = _surname_key(cited.organization)
    either_order = recorded.family + recorded.given, recorded.given + recorded.family
    return recorded if whole and whole in map(_surname_key, either_order) else cited


def _cannot_compare(cited: list[CanonicalAuthor], recorded: list[CanonicalAuthor]) -> bool:
    """Whether all that sets the two lists apart is that names are written in different scripts."""
    if len(cited) != len(recorded):
        return False
    pairs = [(c, r, _scripts_differ(c, r)) for c, r in zip(cited, recorded)]
    return (any(differ for _, _, differ in pairs)
            and all(differ or _same_author(c, r) for c, r, differ in pairs))


def _compare_authors(source: Source, record: CanonicalRecord) -> list[CitationFinding]:
    findings: list[CitationFinding] = []
    where = record.provider
    cited = _source_authors(source)
    if not (cited and record.authors):
        return findings
    cited = [*map(_in_parts, cited, record.authors), *cited[len(record.authors):]]
    listed = "; ".join(a.organization or f"{a.family}, {a.given}".strip(", ") for a in record.authors)
    if _cannot_compare(cited, record.authors):
        return [CitationFinding(
            AUTHOR_SCRIPT, "authors",
            f"Authors cannot be compared: the citation and {where} write them in different scripts. "
            f"{where} lists: {listed}", "warning", where)]
    cited_kind = "organization" if all(a.is_organization for a in cited) else "individual"
    if cited_kind != record.author_kind:
        findings.append(CitationFinding(
            AUTHOR_TYPE_MISMATCH, "authors",
            f"Cited as {cited_kind} author but {where} lists {record.author_kind} author(s): " + listed,
            "error", where))
    elif cited_kind == "individual":
        cited_keys = [_surname_key(a.family) for a in cited]
        record_keys = [_surname_key(a.family) for a in record.authors]
        if cited_keys == record_keys:
            for c_author, r_author in zip(cited, record.authors):
                ci, ri = _initial(c_author.given), _initial(r_author.given)
                if ci and ri and ci != ri:
                    findings.append(CitationFinding(
                        AUTHOR_MISMATCH, "authors",
                        f"Given name or initial differs for {c_author.family}: cited "
                        f"'{c_author.given}' vs {where} '{r_author.given}'.", "error", where))
        if cited_keys != record_keys:
            missing = [k for k in record_keys if k not in cited_keys]
            extra = [k for k in cited_keys if k not in record_keys]
            detail = []
            if missing:
                detail.append("missing " + ", ".join(missing))
            if extra:
                detail.append("not in record: " + ", ".join(extra))
            if not detail:
                detail.append("different order")
            findings.append(CitationFinding(
                AUTHOR_MISMATCH, "authors",
                f"Author list differs from {where} ({'; '.join(detail)}).", "error", where))
    else:
        if not any(_same_organization(c.organization, r.organization)
                   for c in cited for r in record.authors):
            findings.append(CitationFinding(
                AUTHOR_MISMATCH, "authors",
                f"Organizational author differs from {where}.", "error", where))
    return findings


def _best_title_similarity(cited: str, record: CanonicalRecord) -> float:
    titles = [t for t in (record.title, *record.other_titles) if t]
    return max((_title_similarity(cited, t) for t in titles), default=0.0)


def _version_key(version: str) -> str:
    return re.sub(r"^(?:version|v)\.?\s*(?=\d)", "", version.strip(), flags=re.IGNORECASE).casefold()


def _compare_to_record(source: Source, record: CanonicalRecord) -> list[CitationFinding]:
    """Field-level disagreements between a source's citation data and one record."""
    findings = _compare_authors(source, record)
    where = record.provider

    # Year.
    cited_year = _source_year(source)
    if cited_year is not None and record.year is not None and cited_year != record.year:
        findings.append(CitationFinding(
            YEAR_MISMATCH, "publication_date",
            f"Cited year {cited_year} differs from {where} year {record.year}.", "error", where))

    # Edition: only compare when both sides state one.
    record_ed = edition_tokens(record.edition, record.title, doi=record.doi)
    cited_ed = _source_edition_tokens(source)
    if record_ed and cited_ed and record_ed != cited_ed:
        findings.append(CitationFinding(
            EDITION_MISMATCH, "edition",
            f"Edition markers differ: cited {sorted(cited_ed)} vs {where} {sorted(record_ed)}.",
            "error", where))
    elif record_ed and not cited_ed:
        findings.append(CitationFinding(
            EDITION_NOT_STATED, "edition",
            f"The citation states no edition, but {where} identifies this work as {sorted(record_ed)}.",
            "warning", where))

    # Version: only compare when both sides state one.
    cited_version = str(source.freshness.source_version or "")
    if (record.version and cited_version and _version_key(cited_version) != _version_key(record.version)
            and not any(f.code == EDITION_MISMATCH for f in findings)):
        findings.append(CitationFinding(
            EDITION_MISMATCH, "edition",
            f"Cited version '{cited_version}' differs from {where} version '{record.version}'.",
            "error", where))

    # Title. Without a main title the record cannot contradict the citation's.
    if source.title and record.title:
        similarity = _best_title_similarity(source.title, record)
        if similarity < TITLE_MATCH_THRESHOLD:
            findings.append(CitationFinding(
                TITLE_MISMATCH, "title",
                f"Cited title does not match {where} title (similarity {similarity:.2f}).",
                "error", where))

    # Publisher identifier (e.g. a report number) against the source's own.
    cited_id = _norm_identifier(source.freshness.document_identifier or "")
    if cited_id and record.identifier and cited_id != _norm_identifier(record.identifier):
        findings.append(CitationFinding(
            IDENTIFIER_MISMATCH, "identifier",
            f"Cited identifier '{source.freshness.document_identifier}' differs from {where} "
            f"identifier '{record.identifier}'.", "error", where))

    # DOI.
    if source.doi and record.doi and normalize_doi(source.doi).lower() != normalize_doi(record.doi).lower():
        findings.append(CitationFinding(
            DOI_MISMATCH, "doi",
            f"Cited DOI differs from the DOI in the {where} record.", "error", where))
    return findings


def _uncompared(findings: list[CitationFinding]) -> list[CitationFinding]:
    return [f for f in findings if f.code == AUTHOR_SCRIPT]


def _thin_record_notes(record: CanonicalRecord) -> list[CitationFinding]:
    """Flag records too sparse to confirm what they were asked to confirm."""
    missing = []
    if not record.authors:
        missing.append("authors")
    if record.year is None:
        missing.append("year")
    if not record.title:
        missing.append("title")
    if not missing:
        return []
    return [CitationFinding(RECORD_THIN, "record",
                            f"{record.provider} record lacks {', '.join(missing)}.", "info", record.provider)]


def _missing_fields(source: Source) -> list[str]:
    missing = []
    if not source.title:
        missing.append("title")
    if not source.authors:
        missing.append("authors")
    if source.publication_date is None:
        missing.append("publication_date")
    if not (source.doi or source.url):
        missing.append("doi_or_url")
    return missing


_REVIEW_ONLY_CODES = {EDITION_NOT_STATED, AUTHOR_SCRIPT}
_DEPENDENT_CODES = {IDENTIFIER_MISMATCH, AUTHOR_MISMATCH, AUTHOR_TYPE_MISMATCH, YEAR_MISMATCH, EDITION_MISMATCH,
                    TITLE_MISMATCH, DOI_MISMATCH}


def verify_citation(
    source: Source,
    records: list[CanonicalRecord],
    unavailable: list[str] | None = None,
) -> CitationVerification:
    """Decide the state of one citation from the records gathered for it."""
    result = _decide(source, records, unavailable)
    if not result.resolved and records:
        result.resolved = _resolved_fields(source, records)
    return result


def _decide(
    source: Source,
    records: list[CanonicalRecord],
    unavailable: list[str] | None = None,
) -> CitationVerification:
    unavailable = unavailable or []
    findings: list[CitationFinding] = []

    missing = _missing_fields(source)
    if missing:
        findings.append(CitationFinding(
            METADATA_MISSING, "source", "Source lacks " + ", ".join(missing) + ".", "error"))
        return CitationVerification(source.id, source.title, CitationState.INCOMPLETE, findings, records)

    for name in unavailable:
        findings.append(CitationFinding(
            PROVIDER_UNAVAILABLE, "provider",
            f"{name} could not be reached; this is not evidence the citation is wrong.", "info", name))

    if not records:
        findings.append(CitationFinding(NO_RECORD, "source", "No authoritative record was retrieved.", "info"))
        return CitationVerification(source.id, source.title, CitationState.UNVERIFIABLE, findings, records)

    per_record = {id(r): _compare_to_record(source, r) for r in records}
    for r in records:
        findings.extend(_thin_record_notes(r))

    def rank(r: CanonicalRecord) -> int:
        return _AUTHORITY_RANK.get(r.authority, 0)

    # The most authoritative record *for each field* decides that field. A publisher record that
    # states no year cannot vouch for a year; the best record that does state it decides.
    uncompared = [f for r in records for f in _uncompared(per_record[id(r)])]
    field_rank = {
        fld: max((rank(r) for r in records
                  if _has_field(r, fld) and not (fld == "authors" and _uncompared(per_record[id(r)]))),
                 default=0)
        for fld in _FIELDS
    }
    review_findings = [f for r in records for f in per_record[id(r)] if f.code in _REVIEW_ONLY_CODES]
    decisive = [(r, f) for r in records for f in per_record[id(r)]
                if f.code not in _REVIEW_ONLY_CODES and rank(r) == field_rank.get(f.field, 0)]
    top_findings = [f for _, f in decisive]
    top_names = sorted({r.provider for r, _ in decisive})
    disputed_fields = {f.field for f in top_findings}

    # Do the records disagree among themselves on a field the citation depends on?
    conflicts: list[CitationFinding] = []
    for r in records:
        for f in per_record[id(r)]:
            if (f.code in _DEPENDENT_CODES and f.code not in _REVIEW_ONLY_CODES
                    and rank(r) < field_rank.get(f.field, 0) and f.code not in {x.code for x in top_findings}):
                conflicts.append(CitationFinding(
                    RECORDS_CONFLICT, f.field,
                    f"{r.provider} disagrees with the citation on {f.field}, but a higher-authority record "
                    f"agrees with it: {f.message}", "info", r.provider))

    if top_findings:
        # If a lower-authority record agrees with the citation on a disputed field, the
        # authorities conflict, so human judgment is required.
        agreeing = [r for r in records
                    if any(_has_field(r, fld) and rank(r) < field_rank[fld] for fld in disputed_fields)
                    and not any(f.field in disputed_fields for f in per_record[id(r)])]
        findings.extend(top_findings + uncompared)
        if agreeing:
            findings.append(CitationFinding(
                RECORDS_CONFLICT, "records",
                "Records disagree: " + ", ".join(r.provider for r in agreeing)
                + " support the citation but " + ", ".join(top_names) + " do not.", "warning"))
            state = CitationState.NEEDS_REVIEW
        else:
            state = CitationState.MISMATCH
        return CitationVerification(source.id, source.title, state, findings, records)

    findings.extend(conflicts + review_findings)

    # A year the records disagree about is never settled silently. It is accepted only when
    # the citation matches a year the publisher itself states as the way to cite the work.
    years = {r.provider: r.year for r in records if r.year is not None}
    if len(set(years.values())) > 1:
        citing = [r for r in records if r.year == _source_year(source)]
        authoritative = [r for r in citing if r.year_source == "cite_as"]
        if not authoritative:
            findings.append(CitationFinding(
                YEAR_UNCERTAIN, "publication_date",
                "Records give different years (" + ", ".join(f"{k}: {v}" for k, v in sorted(years.items()))
                + ") and no publisher cite-as statement settles it; choose the year deliberately.",
                "warning"))
            return CitationVerification(source.id, source.title, CitationState.NEEDS_REVIEW, findings,
                                        records, _resolved_fields(source, records))

    # Withdrawn or superseded works are cited knowingly or not at all.
    for r in records:
        if r.status == "withdrawn":
            findings.append(CitationFinding(
                SOURCE_WITHDRAWN, "status", f"{r.provider} reports this work is withdrawn.", "warning", r.provider))
        elif r.status == "superseded":
            findings.append(CitationFinding(
                SOURCE_SUPERSEDED, "status", f"{r.provider} reports a newer edition supersedes this work.",
                "info", r.provider))
    if any(f.code == SOURCE_WITHDRAWN for f in findings):
        return CitationVerification(source.id, source.title, CitationState.NEEDS_REVIEW, findings, records,
                                    _resolved_fields(source, records))

    # No hard disagreement with the best record. A record that cannot test authors, year or
    # title leaves the citation unconfirmed on those fields.
    confirmed = {
        "authors": any(r.authors and not _uncompared(per_record[id(r)]) for r in records),
        "year": any(r.year is not None for r in records),
        "title": any(_best_title_similarity(source.title, r) >= TITLE_MATCH_THRESHOLD for r in records),
    }
    if not all(confirmed.values()):
        findings.append(CitationFinding(
            RECORD_THIN, "record",
            "Records could not confirm " + " or ".join(n for n, ok in confirmed.items() if not ok) + ".",
            "warning"))
        return CitationVerification(source.id, source.title, CitationState.NEEDS_REVIEW, findings, records,
                                    _resolved_fields(source, records))
    if review_findings:
        return CitationVerification(source.id, source.title, CitationState.NEEDS_REVIEW, findings, records,
                                    _resolved_fields(source, records))
    return CitationVerification(source.id, source.title, CitationState.VERIFIED, findings, records,
                                _resolved_fields(source, records))


_FIELDS = ("authors", "publication_date", "title", "edition", "identifier", "doi")


def _has_field(record: CanonicalRecord, fld: str) -> bool:
    if fld == "authors":
        return bool(record.authors)
    if fld == "publication_date":
        return record.year is not None
    if fld == "title":
        return bool(record.title)
    if fld == "edition":
        return bool(record.version or edition_tokens(record.edition, record.title, doi=record.doi))
    if fld == "identifier":
        return bool(record.identifier)
    if fld == "doi":
        return bool(record.doi)
    return False


def _resolved_fields(source: Source, records: list[CanonicalRecord]) -> dict[str, dict[str, Any]]:
    """For each field, the value the citation was checked against and who stated it."""
    ranked = sorted(records, key=lambda r: -_AUTHORITY_RANK.get(r.authority, 0))
    resolved: dict[str, dict[str, Any]] = {}
    for r in ranked:
        if r.year is not None and "year" not in resolved:
            resolved["year"] = {"value": r.year, "provider": r.provider, "authority": r.authority,
                                "basis": r.year_source or "unspecified"}
        if r.authors and "authors" not in resolved:
            resolved["authors"] = {"value": [a.organization or f"{a.family}, {a.given}".strip(", ")
                                             for a in r.authors],
                                   "provider": r.provider, "authority": r.authority, "basis": "record"}
        if r.title and "title" not in resolved:
            resolved["title"] = {"value": r.title, "provider": r.provider, "authority": r.authority,
                                 "basis": "record"}
        if r.doi and "doi" not in resolved:
            resolved["doi"] = {"value": normalize_doi(r.doi), "provider": r.provider, "authority": r.authority,
                               "basis": "record"}
        if r.identifier and "identifier" not in resolved:
            resolved["identifier"] = {"value": r.identifier, "provider": r.provider, "authority": r.authority,
                                      "basis": "record"}
        if r.dates and "dates" not in resolved:
            resolved["dates"] = {"value": dict(r.dates), "provider": r.provider, "authority": r.authority,
                                 "basis": "record"}
    return resolved


# --------------------------------------------------------------- providers


class RecordFileProvider:
    """Canonical records supplied or recorded in a JSON file.

    Used for publisher records that have no stable API (an issuing body's
    publication page or document cover), and for offline or recorded runs.
    The file is a list of records, each with at least "provider" and one of
    "doi" or "url" to key on.
    """

    def __init__(self, path: str | Path, name: str | None = None) -> None:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        records = raw.get("records") if isinstance(raw, dict) else raw
        if not isinstance(records, list):
            raise ValueError(f"{path}: a file of records is a JSON list, or has the field records with one")
        self._records, unknown = [], {}
        for entry in records:
            record, problems = _read_record(entry)
            self._records.append(record)
            for problem in problems:
                unknown.setdefault(problem, []).append(f"the record of {_record_name(entry)}")
        say_unknown(unknown)
        self.name = name or "records-file"

    def fetch(self, source: Source) -> CanonicalRecord | None:
        doi = normalize_doi(source.doi).lower() if source.doi else ""
        url = (source.url or "").rstrip("/").lower()
        for record in self._records:
            if doi and record.doi and normalize_doi(record.doi).lower() == doi:
                return record
            if url and record.url and record.url.rstrip("/").lower() == url:
                return record
        return None


def _record_name(entry: dict) -> str:
    return str(entry.get("doi") or entry.get("url") or entry.get("title") or "a work without a title")


def _read_record(entry: Any) -> tuple[CanonicalRecord, list[str]]:
    """A record from an entry of a file, and the fields there that HowlWriter does not know."""
    if not isinstance(entry, dict):
        raise ValueError(f"A record needs fields such as doi and title, and this is none: {entry!r:.80}")
    read = read_fields({"provider": "records-file", **entry}, CanonicalRecord)
    if read.unusable:
        raise ValueError(f"The record of {_record_name(entry)}: {'; '.join(read.unusable)}")
    authors = [CanonicalAuthor(**author) for author in read.fields.pop("authors", [])]
    return CanonicalRecord(**read.fields, authors=authors), read.unknown


class _RegistryProvider:
    """A DOI registry's record, fetched through the SSRF-safe client."""

    name: str
    #: A registry that is asked only when this provider gave no record.
    fallback_for: str | None = None

    def __init__(self, verifier: SourceIntegrityVerifier | None = None) -> None:
        self._verifier = verifier or SourceIntegrityVerifier()

    def _url(self, doi: str) -> str | None:
        raise NotImplementedError

    def _record(self, payload: Any) -> CanonicalRecord:
        raise NotImplementedError

    def fetch(self, source: Source) -> CanonicalRecord | None:
        if not source.doi:
            return None
        url = self._url(source.doi)
        if url is None:
            return None  # not a DOI; no request is made
        headers = {"User-Agent": "HowlWriter-CitationVerification/1.0"}
        try:
            with self._verifier._build_client() as client:
                response = client.get(url, headers=headers)
        except SSRFSecurityError as exc:
            raise ProviderUnavailable(f"blocked: {exc}") from exc
        except Exception as exc:  # network failure, timeout, TLS: not evidence about the citation
            raise ProviderUnavailable(f"{type(exc).__name__}: {exc}") from exc
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise ProviderUnavailable(f"HTTP {response.status_code}")
        try:
            return self._record(response.json())
        except Exception as exc:
            raise ProviderUnavailable("unparseable response") from exc


class CrossrefProvider(_RegistryProvider):
    name = "crossref"

    def _url(self, doi: str) -> str | None:
        return crossref_works_url(doi)

    def _record(self, payload: Any) -> CanonicalRecord:
        return crossref_message_to_record(payload["message"])


class DataCiteProvider(_RegistryProvider):
    name = "datacite"
    fallback_for = "crossref"

    def _url(self, doi: str) -> str | None:
        return datacite_works_url(doi)

    def _record(self, payload: Any) -> CanonicalRecord:
        return datacite_attributes_to_record(datacite_attributes(payload))


def registry_providers(verifier: SourceIntegrityVerifier | None = None) -> list[RecordProvider]:
    """The DOI registries a citation is checked against, in the order they are asked."""
    return [CrossrefProvider(verifier), DataCiteProvider(verifier)]


def crossref_message_to_record(message: dict) -> CanonicalRecord:
    authors: list[CanonicalAuthor] = []
    for a in message.get("author", []) or []:
        if a.get("family"):
            authors.append(CanonicalAuthor(family=a["family"], given=a.get("given", "")))
        elif a.get("name"):
            authors.append(CanonicalAuthor(organization=a["name"]))
    parts = ((message.get("issued") or message.get("published") or {}).get("date-parts") or [[None]])[0]
    year = parts[0] if parts and isinstance(parts[0], int) else None
    title, forms = crossref_titles(message)
    return CanonicalRecord(
        provider="crossref", authority=AUTHORITY_REGISTRY,
        title=title, other_titles=[t for t in forms if t != title], authors=authors, year=year,
        doi=message.get("DOI", ""), url=message.get("URL", ""))


_DATACITE_DATES = {"Issued": "published", "Updated": "updated", "Withdrawn": "withdrawn"}


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _dicts(value: Any) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _datacite_author(creator: dict) -> CanonicalAuthor | None:
    name, family = _text(creator.get("name")), _text(creator.get("familyName"))
    if creator.get("nameType") == "Organizational":
        return CanonicalAuthor(organization=name) if name else None
    if family:
        return CanonicalAuthor(family=family, given=_text(creator.get("givenName")))
    # A bare name is read the way the citation's own authors are, so the two compare alike.
    return _parse_author(name) if name else None


def datacite_attributes_to_record(attributes: dict) -> CanonicalRecord:
    """Only what the record states; a missing or mistyped field stays empty."""
    year = attributes.get("publicationYear")
    dates = {
        _DATACITE_DATES[kind]: _text(entry.get("date"))
        for entry in _dicts(attributes.get("dates"))
        if (kind := _text(entry.get("dateType"))) in _DATACITE_DATES and _text(entry.get("date"))
    }
    authors = [_datacite_author(c) for c in _dicts(attributes.get("creators"))]
    title, forms = datacite_titles(attributes)
    return CanonicalRecord(
        provider="datacite", authority=AUTHORITY_REGISTRY, version=_text(attributes.get("version")),
        title=title, other_titles=[t for t in forms if t != title], authors=[a for a in authors if a],
        year=year if type(year) is int else None, dates=dates,
        status="withdrawn" if "withdrawn" in dates else "",
        doi=_text(attributes.get("doi")), url=_text(attributes.get("url")))


def verify_sources(
    sources: list[Source],
    providers: list[RecordProvider],
) -> list[CitationVerification]:
    """Gather records per source from every provider and decide each citation."""
    results: list[CitationVerification] = []
    for source in sources:
        records: list[CanonicalRecord] = []
        unavailable: list[str] = []
        answered: set[str] = set()
        for provider in providers:
            if getattr(provider, "fallback_for", None) in answered:
                continue
            try:
                record = provider.fetch(source)
            except ProviderUnavailable:
                unavailable.append(provider.name)
                continue
            if record is not None:
                records.append(record)
                answered.add(provider.name)
        results.append(verify_citation(source, records, unavailable))
    return results


def worst_state(results: list[CitationVerification]) -> CitationState:
    """Aggregate: MISMATCH > NEEDS_REVIEW > INCOMPLETE > UNVERIFIABLE > VERIFIED.

    Nothing to aggregate is not "verified": an empty list is UNVERIFIABLE.
    """
    if not results:
        return CitationState.UNVERIFIABLE
    order = [CitationState.MISMATCH, CitationState.NEEDS_REVIEW, CitationState.INCOMPLETE,
             CitationState.UNVERIFIABLE, CitationState.VERIFIED]
    for state in order:
        if any(r.state == state for r in results):
            return state
    return CitationState.VERIFIED
