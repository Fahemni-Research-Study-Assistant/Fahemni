from app.services.text_cleanup import clean_text


def test_normalizes_whitespace():
    text = "Hello   world\t \r\nNext  line"
    assert clean_text(text) == "Hello world\nNext line"


def test_preserves_paragraphs():
    text = "Introduction\n\n\n\nFirst paragraph."
    assert clean_text(text) == "Introduction\n\nFirst paragraph."


def test_replaces_nonbreaking_spaces():
    assert clean_text("Deep\u00a0Learning") == "Deep Learning"


def test_handles_empty_text():
    assert clean_text("  \n\t  ") == ""
