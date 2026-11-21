import pymupdf

from app.services.pdf_extractor import extract_pdf


def test_extract_two_pages():
    doc = pymupdf.open()

    first = doc.new_page()
    first.insert_text((72, 72), "Introduction to AI")

    second = doc.new_page()
    second.insert_text((72, 72), "Machine learning methods")

    data = doc.tobytes()
    doc.close()

    result = extract_pdf(data)

    assert result["page_count"] == 2
    assert len(result["pages"]) == 2

    assert "Introduction to AI" in result["pages"][0]["text"]
    assert "Machine learning methods" in result["pages"][1]["text"]

    assert result["pages"][0]["page_number"] == 1
    assert result["pages"][1]["page_number"] == 2

    assert result["pages"][0]["source_id"] == (
        f"{result['paper_id']}:p1"
    )
    assert result["pages"][1]["source_id"] == (
        f"{result['paper_id']}:p2"
    )
    
def test_sections_across_pages():
    import pymupdf

    doc = pymupdf.open()

    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        "1 Introduction\nThis paper introduces the problem."
    )

    page2 = doc.new_page()
    page2.insert_text(
        (72, 72),
        "The introduction continues on this page."
    )

    page3 = doc.new_page()
    page3.insert_text(
        (72, 72),
        "2 Methodology\nWe describe our approach."
    )

    pdf_data = doc.tobytes()
    doc.close()

    result = extract_pdf(pdf_data)

    assert result["page_count"] == 3
    assert len(result["sections"]) == 2

    assert result["sections"][0]["title"] == "Introduction"
    assert result["sections"][0]["page_number"] == 1

    assert result["sections"][1]["title"] == "Methodology"
    assert result["sections"][1]["page_number"] == 3

    assert result["pages"][0]["section"] == "Introduction"
    assert result["pages"][1]["section"] == "Introduction"
    assert result["pages"][2]["section"] == "Methodology"

    for page in result["pages"]:
        expected_id = f'{result["paper_id"]}:p{page["page_number"]}'
        assert page["source_id"] == expected_id

