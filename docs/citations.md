# Citations

`howlwriter cite <style> sources.json` prints citations and
`howlwriter references <style> sources.json` prints the reference page. The
styles are `apa7`, `mla`, `chicago`, `ieee` and `harvard`. `cite --form`
selects `page` (the default), `reference`, `in-text` or `narrative`.
`references` prints the same text as `cite --form page`, and `--out` writes it
to a file.

Italics are written as `*...*` with `--markdown`. Without the flag the same
text has no asterisks.

The rest of HowlWriter (academic papers, assignment packages, the web app)
uses APA 7.

## The source file

`howlwriter research "tides" --out sources.json` writes one, and you can write one by hand. It is a
list of works:

```json
[
  {
    "id": "S001",
    "title": "Tides of the Northern Coast",
    "authors": ["Quill, Ada", "Harbour Agency"],
    "publication_date": "2014-05",
    "source_type": "journal_article",
    "container_title": "Journal of Coasts",
    "volume": "12",
    "issue": "3",
    "pages": "44-58",
    "doi": "10.5555/tides",
    "retrieved_text": "The part of the work that supports what you write."
  }
]
```

Only `id` is required. A date is a year, a month or a day (`2014`, `2014-05`, `2014-05-31`). The other
fields are `publisher`, `url`, `access_date`, and what research records about a work, such as
`evidence_depth`. `source_type` is `website`, `journal_article`, `book`, `news_article`, `report`,
`dataset`, `interview` or `other`. The claims of a paper are checked against `retrieved_text`.
`authors` can also be one text, `"Quill, Ada; Harbour Agency"`.

A field under another name, such as `published_date` or `year`, is not read. The commands name it on
stderr, because the work has no date then and a citation with a year does not fit it. A value that
cannot be read, such as the date `May 2014` or an author with the fields `family` and `given`, is an
error that names the work.

## The styles

In-text and narrative forms are computed from the whole list, in file order,
because a label can depend on the other entries.

**APA 7** (`apa7`). Alphabetical by author, or by title without its article. In
text `(Quill, 2014)`. Works of the same authors and year get letters (2014a,
2014b) in the order of their titles, again without the article. So do works
without an author that share title and year. A journal article with a recorded
journal prints journal, volume, issue and pages in place of the publisher.
A newspaper or site with a recorded container prints it. Titles are put in
sentence case.

**MLA 9** (`mla`). Alphabetical by author, or by title without its article.
Headline capitals with all prepositions small. Three or more authors become
"et al.". A later work of the same authors starts with `---.`, and the text
then adds a short title. An organisation that is author and publisher is left
out as author only when the publisher is really printed. A page names the site
and, if different, its publisher. The second number of a page range is
shortened (300-14, 103-04). Web addresses lose `https://`; DOIs stay links. The
access date is printed only for an undated work.

**Chicago 18, author-date** (`chicago`). Headline capitals with prepositions of
up to four letters small. Up to six authors, otherwise the first three and
"et al.". Undated works say `n.d.`, with the access date if there is one. A
newspaper loses its initial "The". Data sets follow the book form, because the
guides used show no other.

**IEEE** (`ieee`). Numbered in file order, not sorted. Sentence case for the
titles of articles and pages, headline capitals for books. A page prints its
own date unless a day of access is printed. An undated entry says "(n.d.)"
unless a day of access is printed. Up to six authors,
otherwise the first and "et al.". Journal names are printed as recorded.

**Harvard, Cite Them Right** (`harvard`). Alphabetical. Sentence case, single
quotation marks around article titles. Up to ten authors in the reference and
three in the text. A DOI link is preferred to a web address with its access
date.

## Labels in the text

For MLA, Chicago and Harvard a label points to one work.

* First authors who share a surname get initials, or the whole given name when
  the initials are the same.
* Given names that could belong to one person ("G." and "Grete") do not count
  as two people.
* Chicago and Harvard name as many authors as needed until two lists of the
  same year differ.
* What is still equal gets letters in the order of the page (Chicago and
  Harvard) or a short title (MLA).
* A short title is the whole title when another work has the same part before
  the colon.
* When MLA titles are equal too, the first recorded fact that differs follows
  in square brackets: `("Annual Report" [2020])`. If nothing differs, a warning
  says that both works have the same label.

## Titles and names

* Elisions, "v." and single small letters other than articles stay as typed.
* Titles in other scripts stay as they are.
* A period that belongs to an abbreviation (etc., al., Inc., Jr.) stays.
* A name written as "Family, Given" decides how it is sorted and shortened.
* A source of type "other" with a container and a volume, issue or pages is
  printed as an article.

## Papers

A drafted paper is searched for the labels that the writer was given. Any other
citation needs the whole name of an author or, for a work without one, the
title. A shortened or differently spelled name counts when exactly one work of
that year fits: "World Bank" for "The World Bank", "Muller" for "Müller". What
fits no work is reported as unresolved, and so is an abbreviation that stands
for a name.

A date in parentheses is no citation: `(December 2021)`, `(March 9, 2023)`,
`(In 2021, the agency revised it.)`. With a comma after the month it names an
author: `(May, 2020)`.

## Source fields

Besides title, authors, publisher, dates, URL, DOI and type, a source may
record `container_title` (the journal or other container), `volume`, `issue`
and `pages`. All four are optional, so older files still load. Research fills
them from Crossref. A date may be a day, a month (`2020-05`) or a year (`2020`),
and a single author may be plain text instead of a list.

## Nothing is invented

A missing fact is left out, or written the way the style writes it, and named
in a `CITATION_METADATA_MISSING` warning on stderr. A converted title raises
`CITATION_TITLE_CASE`, because proper nouns may need a manual check. A
recorded container title, volume, issue or page range that an entry does not
print raises `CITATION_METADATA_UNUSED`.

* The publisher of a journal article is not treated as its journal. The one
  exception: `container_title` is missing and the publisher's own name says it
  is a periodical (Journal, Review, Proceedings, Transactions, Quarterly,
  Annals, Bulletin, Magazine or Letters).
* A lone author "Unknown" means no author.
* A publication date of January 1 prints only the year, and the first of any
  other month only month and year, because research stores partial dates that
  way. Access dates are printed in full.

## Not attempted

* Automatic journal abbreviations.
* Editors, translators, editions and chapters.
* Page numbers in text.
* APA 7 does not tell apart authors who share a surname, or lists of authors
  that "et al." makes equal.
* Titles are treated as English.
* A publisher that is also the author is not repeated.
* Chicago keeps page ranges in full.
* Recognising every proper noun when a title changes case.

Organisations are recognised by words in their names, so an unusual one may be
inverted like a person. Citation validation (whether a cited source really
exists and says what is claimed) is not part of formatting.
