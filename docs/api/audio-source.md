# Audio Source Mapping

## Endpoint

`POST /papers/{paper_id}/audio-source`

Maps a PDF text selection or section to the original stored PDF text.

The response includes:
- Extracted text
- Source IDs
- Page numbers
- Start and end character offsets

## Section mapping

For a section request, provide:

- `kind`: `"section"`
- `page_number`: Page containing the section heading
- `heading_offset`: Character offset where the heading begins

A section can span multiple pages and include its numbered subsections.

Section boundaries are detected using expected consecutive section numbers. For example, section `3` stops at section `4`, rather than at unrelated numbered content such as `90 Accuracy`.

Headings that can be selected:

- Numbered headings, such as `1. Introduction` or `2.1 Data`.
- Roman numbered headings in capitals, such as `IV. METHODOLOGY`. They end at the next Roman number.
- Well-known unnumbered headings on their own line, such as `Abstract`, `Introduction`, `Summary` or `References`, and `Abstract`, `Index Terms` or `Keywords` followed by text on the same line. They end at the next unnumbered or Roman heading, or where section `1` or `2` begins.

The last numbered section ends before the acknowledgments, references or appendix.

## Section detection limitations

Section detection is heuristic rather than a full structural PDF parser.

- A numbered list item such as `2.` inside section `1` may still be mistaken for the next heading.
- A section may extend beyond its intended boundary if the next heading is missing or not recognized.
- Numbered table rows and page headers that do not match the expected next section number are not treated as section boundaries.

These limitations should be considered when selecting PDF sections for audio generation.
