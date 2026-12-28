"""What kind of authority a source has, and which cited sources do not count as scholarly or authoritative."""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Iterable

from howlwriter.domain.source import (
    ORIGIN_ASSIGNMENT_MATERIALS,
    ORIGIN_AUTOMATIC_RESEARCH,
    Source,
    SourceAuthority,
    SourceType,
)


# Primary law domains and patterns
_PRIMARY_LAW_DOMAINS = (
    "eur-lex.europa.eu",
    "curia.europa.eu",
    "congress.gov",
    "uscode.house.gov",
    "federalregister.gov",
    "legislation.gov.uk",
    "legifrance.gouv.fr",
)

# Government & regulatory agencies
_GOVERNMENT_DOMAINS = (
    "cisa.gov",
    "ftc.gov",
    "fcc.gov",
    "sec.gov",
    "hhs.gov",
    "justice.gov",
    "europa.eu",
    "ico.org.uk",
    "cnil.fr",
)

#: cisa.gov, www.gov.uk, cyber.gov.au
_GOVERNMENT_HOST = re.compile(r"(?:^|\.)(?:gov|mil)(?:\.[a-z]{2})?$")

# Standards bodies
_STANDARD_DOMAINS = (
    "nist.gov",
    "csrc.nist.gov",
    "iso.org",
    "ietf.org",
    "rfc-editor.org",
    "w3.org",
    "standards.ieee.org",
    "oasis-open.org",
)

# Scholarly publishers and repositories
_SCHOLARLY_DOMAINS = (
    "arxiv.org",
    "doi.org",
    "crossref.org",
    "acm.org",
    "ieee.org",
    "sciencedirect.com",
    "springer.com",
    "nature.com",
    "cell.com",
    "ncbi.nlm.nih.gov",
    "semanticscholar.org",
    "jstor.org",
)

# Major primary vendor and CVE technical documentation
_VENDOR_PRIMARY_DOMAINS = (
    "mitre.org",
    "docs.microsoft.com",
    "learn.microsoft.com",
    "cloud.google.com",
    "docs.aws.amazon.com",
    "developer.apple.com",
    "kubernetes.io/docs",
)

_NEWS_DOMAINS = (
    "reuters.com",
    "bloomberg.com",
    "apnews.com",
    "bbc.com",
    "nytimes.com",
    "wsj.com",
)


#: In the order in which they are asked: EUR-Lex is law, not only a page of the European Union.
_DOMAINS = (
    (SourceAuthority.PRIMARY_LAW, _PRIMARY_LAW_DOMAINS),
    (SourceAuthority.STANDARD, _STANDARD_DOMAINS),
    (SourceAuthority.GOVERNMENT, _GOVERNMENT_DOMAINS),
    (SourceAuthority.SCHOLARLY, _SCHOLARLY_DOMAINS),
    (SourceAuthority.VENDOR_PRIMARY, _VENDOR_PRIMARY_DOMAINS),
    (SourceAuthority.NEWS, _NEWS_DOMAINS),
)

#: Whole words: "nist" is in "Feminist Press" and "iso" in "The Advisory Board". An agency is one of a
#: state only if its name says for what, because there are news and marketing agencies too.
_PUBLISHERS = (
    (SourceAuthority.STANDARD, re.compile(
        r"\b(?:nist|national institute of standards|iso|ieee standards?|ietf|internet engineering task force|"
        r"rfc editor|w3c|world wide web consortium)\b")),
    (SourceAuthority.PRIMARY_LAW, re.compile(
        r"\b(?:european parliament|european commission|council of the european union|us congress)\b")),
    (SourceAuthority.GOVERNMENT, re.compile(
        r"\b(?:cisa|federal trade commission|ministry of|agency (?:for|of)|"
        r"(?:protection|security|intelligence|emergency management|information systems|research projects|"
        r"standards|medicines|energy|space|environment) agency|"
        r"department of (?:agriculture|commerce|defen[cs]e|education|energy|health|homeland security|housing|"
        r"justice|labor|state|the interior|the treasury|transportation|veterans affairs))\b")),
    (SourceAuthority.VENDOR_PRIMARY, re.compile(r"\bmitre\b")),
)

_TYPES = {
    SourceType.JOURNAL_ARTICLE: SourceAuthority.SCHOLARLY,
    SourceType.NEWS_ARTICLE: SourceAuthority.NEWS,
    SourceType.REPORT: SourceAuthority.INDUSTRY,
    SourceType.BOOK: SourceAuthority.SECONDARY,
}

#: How an assignment can want its sources, the strictest first.
KINDS = PEER_REVIEWED, SCHOLARLY, SCHOLARLY_OR_AUTHORITATIVE = (
    "peer-reviewed", "scholarly", "scholarly or authoritative")

#: Servers for preprints, by their names or by what their DOIs begin with. The journals of Cold Spring Harbor
#: Laboratory have the same 10.1101 as bioRxiv, and letters behind it.
_PREPRINT = re.compile(
    r"\w*rxiv|\bssrn\b|\bpreprints?\b|\bosf\.io\b|researchsquare|authorea|"
    r"\b10\.(?:1101/(?=\d)|21203/|22541/|64898/)", re.IGNORECASE)

#: What the report calls a source that does not count as what the assignment wants.
_TAKEN_FOR = {
    SourceAuthority.PRIMARY_LAW: "a law",
    SourceAuthority.GOVERNMENT: "a publication of a public agency",
    SourceAuthority.STANDARD: "a standard",
    SourceAuthority.VENDOR_PRIMARY: "the documentation of a vendor",
    SourceAuthority.INDUSTRY: "a report of a company",
    SourceAuthority.NEWS: "a news article",
    SourceAuthority.SECONDARY: "a book or a commentary",
    SourceAuthority.COMMUNITY: "a post in a forum or a private blog",
}


def _is_at(url: urllib.parse.ParseResult, place: str) -> bool:
    """Whether the URL is on this domain, or below this path of it ("kubernetes.io/docs")."""
    host, (domain, _, path) = (url.hostname or "").lower(), place.partition("/")
    return (host == domain or host.endswith(f".{domain}")) and url.path.lstrip("/").startswith(path)


def classify_source_authority(source: Source) -> SourceAuthority:
    """Classifies a source's semantic authority using its URL, DOI, publisher and type."""
    address = source.url or (f"https://doi.org/{source.doi}" if source.doi else "")
    if address:
        url = urllib.parse.urlparse(address)
        for authority, places in _DOMAINS:
            if any(_is_at(url, place) for place in places):
                return authority
        if _GOVERNMENT_HOST.search((url.hostname or "").lower()):
            return SourceAuthority.GOVERNMENT
    if source.doi:
        return SourceAuthority.SCHOLARLY
    publisher = (source.publisher or "").lower()
    for authority, names in _PUBLISHERS:
        if names.search(publisher):
            return authority
    return _TYPES.get(source.source_type, SourceAuthority.UNKNOWN)


def _is_preprint(source: Source) -> bool:
    return bool(_PREPRINT.search(f"{source.url} {source.doi} {source.publisher}"))


def _is_no_article(source: Source) -> bool:
    """Whether a database gave another type of work, such as a book. The sources file often has no type."""
    return source.origin == ORIGIN_AUTOMATIC_RESEARCH and source.source_type != SourceType.JOURNAL_ARTICLE


def counts_as(source: Source, kind: str) -> bool:
    """Whether the source is of this one of the KINDS, as far as HowlWriter can tell."""
    if kind == SCHOLARLY_OR_AUTHORITATIVE:
        return source.is_primary_authority
    return source.authority == SourceAuthority.SCHOLARLY and not (
        kind == PEER_REVIEWED and (_is_preprint(source) or _is_no_article(source)))


def _taken_for(source: Source) -> str | None:
    if source.authority == SourceAuthority.SCHOLARLY:
        return "a preprint" if _is_preprint(source) else "a work other than an article"
    return _TAKEN_FOR.get(source.authority)


def sources_of_another_kind(sources: Iterable[Source], kind: str) -> list[str]:
    """Why these sources do not count as `kind`, one line for each that does not.

    Material that came with the assignment is not asked about. A source whose kind HowlWriter cannot
    tell is named too, and the author can settle that in the sources file.
    """
    lines = []
    for source in sources:
        if source.origin != ORIGIN_ASSIGNMENT_MATERIALS and not counts_as(source, kind):
            taken_for = _taken_for(source)
            lines.append(f"{source.title}: HowlWriter " + (
                f"takes it for {taken_for}." if taken_for else "cannot tell what kind of source it is."))
    if lines:
        values = "SCHOLARLY"
        if kind == SCHOLARLY_OR_AUTHORITATIVE:
            values += ", STANDARD, GOVERNMENT, PRIMARY_LAW or VENDOR_PRIMARY"
        lines.append(f"If one of them is {kind}, set its `authority` in the sources file to {values}.")
        if kind == PEER_REVIEWED:
            lines[-1] += " Of a preprint, name the published version."
    return lines
