"""Tests for app/tts/chunking.py."""

from app.tts.chunking import split_text


def test_short_text_is_one_chunk():
    assert split_text("Hello.\n\nWorld.", 100) == ["Hello.\n\nWorld."]


def test_splits_between_sections_before_paragraphs():
    first = "## One\n\n" + "a" * 20
    second = "## Two\n\n" + "b" * 20 + "\n\n" + "c" * 20
    # The first section plus part of the second would fit, but sections stay whole.
    assert split_text(f"{first}\n\n{second}", 70) == [first, second]


def test_bold_line_counts_as_a_section_heading():
    first = "**One**\n" + "a" * 20
    second = "**Two**\n" + "b" * 20 + "\n\n" + "c" * 20
    assert split_text(f"{first}\n\n{second}", 70) == [first, second]


def test_long_section_splits_between_paragraphs():
    paragraphs = ["a" * 30, "b" * 30, "c" * 30]
    assert split_text("\n\n".join(paragraphs), 70) == [
        f"{paragraphs[0]}\n\n{paragraphs[1]}",
        paragraphs[2],
    ]


def test_heading_stays_with_its_text():
    text = "a" * 30 + "\n\n## Heading\n\n" + "b" * 30 + "\n\n" + "c" * 30
    chunks = split_text(text, 50)
    assert chunks == ["a" * 30, "## Heading\n\n" + "b" * 30, "c" * 30]


def test_long_paragraph_splits_between_sentences():
    text = "First sentence here. Second sentence here. Third one."
    assert split_text(text, 45) == ["First sentence here. Second sentence here.", "Third one."]


def test_unbroken_text_is_cut_at_the_limit():
    assert split_text("a" * 25, 10) == ["a" * 10, "a" * 10, "a" * 5]


def test_every_chunk_fits_and_no_words_are_lost():
    text = "\n\n".join(
        f"## Section {i}\n\n" + " ".join(f"Sentence {i}.{j} is here." for j in range(i * 4))
        for i in range(1, 12)
    )
    chunks = split_text(text, 300)
    assert all(len(chunk) <= 300 for chunk in chunks)
    assert " ".join(chunks).split() == text.split()
