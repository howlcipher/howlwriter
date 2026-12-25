# Artifact Publishing, Multi-Format Rendering & Output Management

HowlWriter extends from an editorial and verification pipeline into a complete writing production system capable of taking a verified artifact from specification to polished local deliverables and publishing to explicitly requested destinations.

---

## 1. Core Principles

1. **Destination-Neutral Publishing:** The publishing architecture separates the rendered document from destination-specific APIs via a typed `ArtifactPublisher` protocol.
2. **Human Authority Boundary:** HowlWriter does not publish unverified or failed drafts without explicit human intent. Publishing requires a verification status of `READY` or `PASS`, unless overridden by the user.
3. **Deterministic Output & Collision Safety:** Finished files default to the standard `output/` directory, which is gitignored to avoid repository bloat while preserving an empty `output/.gitkeep`. Existing deliverables are never overwritten silently.
4. **Hermetic Testing & Zero Credential Leakage:** Google Docs and cloud adapters operate using narrowly scoped OAuth2 credentials stored in `~/.howlwriter/credentials/` with strict `0600` filesystem permissions. Tests use a hermetic in-memory test double (`FakeGoogleDocsAdapter`, kept in `tests/fakes/`, not in the installed package).

---

## 2. Artifact Publishing Architecture

### The Publisher Protocol

```python
class ArtifactPublisher(Protocol):
    """Protocol for destination-neutral artifact publishing."""

    @property
    def destination_type(self) -> PublishDestination:
        """The destination type handled by this publisher."""
        ...

    def publish(
        self,
        artifact: PublicationArtifact,
        context: PublishContext,
    ) -> PublishResult:
        """Publish the artifact to the destination."""
        ...
```

### Destination Registry

Publishers register in `PublisherRegistry` (`howlwriter.publishing.registry`):

```python
from howlwriter.publishing import get_publisher, PublishDestination

publisher = get_publisher(PublishDestination.GOOGLE_DOCS)
result = publisher.publish(artifact, context)
```

### Human Authority Gate

Every publishing operation validates the verification status of the artifact. If the verification report has warnings, failures, or is `UNVERIFIED`, publication is blocked:

```
Refusing to publish unverified artifact: Verification status is BLOCKED.
Provide explicit authorization via --allow-unverified to proceed.
```

---

## 3. Google Docs Publishing

### Scopes & Authorization

HowlWriter adheres to the principle of least privilege. It never requests broad account access:
- `https://www.googleapis.com/auth/documents`: Create and edit documents.
- `https://www.googleapis.com/auth/drive.file`: Access only files created or opened by HowlWriter.

### Local Credential Storage

- Tokens are stored locally at: `~/.howlwriter/credentials/google_token.json`
- Directory permissions: `0700` (`rwx------`)
- Token file permissions: `0600` (`rw-------`)
- Tokens and client secrets are gitignored and never committed.

### CLI Authentication Management

```bash
# Check current authentication status
howlwriter google status

# Launch browser OAuth2 consent flow
howlwriter google auth

# Revoke credentials and remove local token
howlwriter google logout
```

### Changing one section

```bash
# Show what would change. Nothing is sent.
howlwriter publish draft.md --to google-docs --update-doc <doc-id> --section "Results" \
  --dry-run --allow-unverified

# At a terminal the command shows the difference and asks before it sends.
howlwriter publish draft.md --to google-docs --update-doc <doc-id> --section "Results" --allow-unverified

# Without a terminal, after the owner agreed to the difference shown.
howlwriter publish draft.md --to google-docs --update-doc <doc-id> --section "Results" \
  --confirm <code> --allow-unverified
```

A section is a heading (Heading 1 to 6, not inside a table) with that name,
ignoring case and spacing, and everything up to the next heading of the same or
a higher level. The heading itself is never changed. A heading without words
does not count, except one that holds only a chip. The file is Markdown: the
text of the section alone, or a larger document with a heading of that name.
Headings below the section keep their distance to it.

Reading the file needs the package `markdown-it-py`, which the extra
`howlwriter[gdocs]` installs.

**Confirmation.** The difference is shown as `-` and `+` lines in Markdown, with
unchanged lines as context. Each line means exactly what the document has or
will have, so you can copy it into the file, with an empty line between two
paragraphs. Tables, images and other objects are only named, in square brackets:
`[image]`. Two paragraphs that differ never look the same: `\*\*Note:\*\*ships`
is text with asterisks, and `**Note:**&#x73;hips` is bold text right before a
letter, which Markdown cannot say in another way.

A character that cannot be seen is shown by its number, such as `&#x202E;`.
Joiners in emoji, and in scripts that are written with them, such as Arabic and
Hindi, stay as they are. Inside code Markdown has no such form. There the
character is shown as `<U+202E>`, which cannot be copied back.

The code after `--confirm` stands for exactly this difference: for the section
with all its formatting, for the notes under the difference and for everything
that would be sent. It stays valid if something changes elsewhere in the
document, or in the file without another result. If the section changed, or the
file now asks for something else, the command shows the present difference and
sends nothing. The write is also refused if the document changed after it was
read.

**What counts as the same.** A paragraph stays as it is if it has the same kind
and level, the same words, and the same bold, italic, struck-through text, code
and links. Outside code only the place of white space counts: several spaces, a
tab and a space that does not break all count as one space. A tab or such a
space that the file has and the document does not have there is written.

**What can be written:** paragraphs, headings, bulleted and numbered lists with
levels, bold, italic, struck-through text (`~~`), code (Courier New), links with
a full web or mail address, line breaks, and code blocks without the name of
their language.

**What is kept:**

- Paragraphs that do not differ are not written again, so their comments stay.
- Tables, images, horizontal lines, section breaks and elements HowlWriter does
  not know stay in place, whether or not the file mentions them. A changed
  paragraph takes the place of the one it shares the most words with. If the file
  leaves a picture out, check in the difference that the text around it is right.
- Empty paragraphs stay. Where the section separates paragraphs with empty
  ones, new paragraphs get one too.
- New and replaced paragraphs take font, size, colour, paragraph layout and an
  indent made of tabs or spaces from a similar paragraph nearby.
- Headings that stay keep the links that lead to them. Text is split off a
  heading only where no other paragraph is next to it, and the difference says
  so. If Google then gives the heading a new id, the result is `UNCONFIRMED` and
  names it.

**What is refused**, with nothing sent:

- A table, an image or a horizontal line in the file that the section does not
  already hold in that order, or a table whose cell text differs.
- Changing or removing a paragraph that holds a footnote, chip, inline image,
  equation, check box, title style, link to a place in the document, a special
  character that Google Docs would remove from new text, or another element. The
  same text and formatting keeps it.
- Changing or removing a heading with a number or a line break, or a list item
  whose level Markdown cannot say, because the list skips one or the item above
  has no words. The same text keeps them, too. New items beside such an item.
- Open suggestions inside the section.
- Images inside a line of text, footnotes, HTML, page breaks, quotations,
  relative links, link titles, links without text, link definitions that nothing
  uses, empty list items or headings, headings with a line break, new check
  boxes, table rows with more cells than the first row, and list items that hold
  more than their text and lists below it.
- Special characters that Google Docs would remove, such as control characters.
- A new numbered list that starts at another number than 1, and a list that
  nests bullets in numbers or numbers in bullets.
- An unknown section name, or two sections with that name.

**What is not compared**, with a note under the difference:

- The picture itself. An image in the file only marks its place.
- Formatting and links in table cells. Only the words of a table count.
- The number a list starts at. Google Docs numbers its lists itself.
- Text of the file outside this section, its YAML front matter, and a horizontal
  line at the end of the section if the document has none there. They are not used.

After writing, the document is read again. Success is reported only if the
section has the intended paragraphs, those that stay look as before, and
everything else is as it was. Otherwise the result is `UNCONFIRMED` with what
differs; Google Docs keeps earlier versions under File > Version history. The
result is also `UNCONFIRMED` if Google's answer got lost and the document does
not show the change.

**Limits:**

- Only the first tab of a document is read and changed.
- Comments and bookmarks in replaced or removed paragraphs lose their place.
- Links to a heading that is replaced or removed may lead nowhere.
- Formatting that Markdown cannot say, such as underline or highlighting, is not
  kept in a replaced paragraph. The difference names what would be lost.
- Google does not tell whether a check box is ticked, so the file is not compared
  with that.
- A list that cannot take a new item as it is (for example a new level of
  nesting) is made again with Google's standard numbering or bullets. The
  difference says so.
- We have not yet tried this against a real Google account. It is tested against
  a stand-in built from Google's API reference. Try it on a copy of a document
  first.

### Folder Targeting & Update Modes

HowlWriter supports organizing documents into specific cloud folders and updating existing files:

```bash
# Create a new document in a specific folder
howlwriter publish draft.md --to google-docs --title "Cybersecurity Report" --folder <folder-id>

# Replace an existing document's content. WARNING: this deletes the whole body
# (tables, images, headings, formatting) and inserts plain text. It is only
# safe for documents that are plain text. See "Existing documents" below.
howlwriter publish draft.md --to google-docs --update-doc <doc-id> --update-mode replace

# Append to an existing document
howlwriter publish draft.md --to google-docs --update-doc <doc-id> --update-mode append
```

#### Existing documents: what `--update-doc` does and does not do

`--update-mode replace` issues one `batchUpdate` containing a `deleteContentRange`
over the entire body followed by a plain-text `insertText`. `--update-mode append`
inserts one plain-text block with a dated separator at the end of the document.
Without `--section`, neither mode reads or preserves structure: **replace will
destroy tables, images, heading/paragraph styles, lists and page structure**, and
Markdown is inserted as literal text rather than being converted to Google Docs
formatting. Do not use `replace` on a rich document.

To revise a rich document, change it section by section with `--section`.

---

## 4. Local Output Management

### Output Directory Structure

- Production outputs are written to `output/` relative to the project root.
- The directory is tracked via `output/.gitkeep`.
- `.gitignore` ignores all generated files:
  ```gitignore
  output/*
  !output/.gitkeep
  ```

### Safe Naming & Path Sanitization

Filenames are sanitized via `safe_filename()` in `howlwriter.output.naming`:
- Converts titles to lowercase kebab-case.
- Rejects directory traversal sequences (`..`) and path separators (`/`, `\`) with `PathTraversalError`.
- Prohibits reserved Windows filenames (`CON`, `PRN`, `AUX`, `NUL`, `COM1-9`, `LPT1-9`).

### Collision Safety

If a file already exists at the target path:
```bash
# By default, collisions raise an error:
OutputCollisionError: File already exists: output/research-paper.docx. Use --overwrite to replace.

# To overwrite safely:
howlwriter paper assignment.yaml --format docx --overwrite
```

### Publication Manifest

Every run that writes deliverables creates or updates `output/publication-manifest.json`:

```json
{
  "run_id": "hw-20260911-200453-f80ebc",
  "generated_at": "2026-09-11T20:04:56.023944+00:00",
  "deliverables": [
    {
      "format": "md",
      "path": "output/cybersecurity-regulations.md",
      "sha256": "0d0917e59a01...",
      "byte_size": 1020
    },
    {
      "format": "docx",
      "path": "output/cybersecurity-regulations.docx",
      "sha256": "80e179d920ad...",
      "byte_size": 37148
    },
    {
      "format": "pdf",
      "path": "output/cybersecurity-regulations.pdf",
      "sha256": "501189e5fb19...",
      "byte_size": 25401
    }
  ]
}
```

---

## 5. Multi-Format Renderers

### Markdown Renderer (`rendering/markdown.py`)
- Standard GitHub Flavored Markdown.
- Optional YAML frontmatter containing metadata: title, authors, date, citation style, word count, and run ID.

### APA 7 DOCX Renderer (`rendering/docx.py`)
Generates native Word documents meeting APA 7 student/professional guidelines:
- 1-inch margins on all sides.
- Times New Roman 12pt typography.
- APA 7 Headings (Level 1: Centered Bold; Level 2: Flush Left Bold; Level 3: Flush Left Bold Italic).
- References section formatted with strict **0.5-inch hanging indents**.
- Native tables with standard APA 3-border format (top border, column header bottom border, table bottom border; zero vertical borders).
- Embedded clickable hyperlinks.

### PDF Renderer (`rendering/pdf.py`)
- Primary engine: **Playwright headless Chromium** with CSS Paged Media (`@page`) rules, page numbering, running heads, and clean typography.
- Fallback engine: **ReportLab** for environments where Chromium is unavailable.

### Combined Document Assembly (`rendering/combined.py`)
For multi-part assignments (such as Discussion Posts with Peer Responses):
- Aggregates individual sections into a unified document structure (`CombinedDocument`).
- Embeds individual section word counts.
- Consolidates and deduplicates citations into a single shared References page at the end of the document.

---

## 6. CLI Usage Summary

```bash
# Generate all three formats from an assignment spec
howlwriter paper assignment.yaml --format md,docx,pdf --output-dir output/

# Generate deliverables and publish to Google Docs in one step
howlwriter paper assignment.yaml --format docx --publish google_docs

# Manually publish an existing draft or deliverable
howlwriter publish output/final_draft.md --to google-docs --title "Final Paper"

# Publish with unverified override when intentionally bypassing gates
howlwriter publish draft.md --to google-docs --allow-unverified
```
