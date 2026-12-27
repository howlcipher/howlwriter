"""What kind of authority a source has, and which cited sources do not count as scholarly or authoritative."""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Iterable

from howlwriter.domain.source import ORIGIN_ASSIGNMENT_MATERIALS, Source, SourceAuthority, SourceType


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

#: What the report calls a source that does not count as scholarly or authoritative.
_OTHER_KINDS = {
    SourceAuthority.INDUSTRY: "HowlWriter takes it for a report of a company.",
    SourceAuthority.NEWS: "HowlWriter takes it for a news article.",
    SourceAuthority.SECONDARY: "HowlWriter takes it for a book or a commentary.",
    SourceAuthority.COMMUNITY: "HowlWriter takes it for a post in a forum or a private blog.",
    SourceAuthority.UNKNOWN: "HowlWriter cannot tell what kind of source it is.",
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


def without_authority(sources: Iterable[Source]) -> list[str]:
    """Why these sources do not count as scholarly or authoritative, one line for each that does not.

    Material that came with the assignment is not asked about. A source whose kind HowlWriter cannot
    tell is named too, and the author can settle that in the sources file.
    """
    lines = [f"{source.title}: {_OTHER_KINDS[source.authority]}" for source in sources
             if source.origin != ORIGIN_ASSIGNMENT_MATERIALS and not source.is_primary_authority]
    if lines:
        lines.append("If one of them is scholarly or from an authority, set its `authority` in the sources "
                     "file to SCHOLARLY, STANDARD, GOVERNMENT, PRIMARY_LAW or VENDOR_PRIMARY.")
    return lines
