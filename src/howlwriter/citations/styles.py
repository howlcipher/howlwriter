"""Citation style registry: one formatter for every style."""

from __future__ import annotations

import enum


class CitationStyle(enum.Enum):
    APA7 = "apa7"
    MLA = "mla"
    CHICAGO = "chicago"
    IEEE = "ieee"
    HARVARD = "harvard"


def get_formatter(style: CitationStyle):
    from howlwriter.citations.apa7 import APA7Formatter
    from howlwriter.citations.chicago import ChicagoFormatter
    from howlwriter.citations.harvard import HarvardFormatter
    from howlwriter.citations.ieee import IEEEFormatter
    from howlwriter.citations.mla import MLAFormatter

    return {
        CitationStyle.APA7: APA7Formatter,
        CitationStyle.MLA: MLAFormatter,
        CitationStyle.CHICAGO: ChicagoFormatter,
        CitationStyle.IEEE: IEEEFormatter,
        CitationStyle.HARVARD: HarvardFormatter,
    }[style]()
