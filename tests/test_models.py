"""Tests for data models."""

from __future__ import annotations

from datetime import date

from custom_components.usccb_daily_readings.models import (
    DailyMass,
    ReadingSection,
    ScriptureCitation,
    SectionType,
    reading_number_from_header,
)


def _mass(sections: tuple[ReadingSection, ...]) -> DailyMass:
    return DailyMass(
        date=date(2026, 11, 24),
        celebration="Test",
        source_url="https://example.org",
        sections=sections,
        language="en",
        translation="NABRE",
        copyright="",
        attribution="USCCB",
    )


def test_reading_number_from_header() -> None:
    """Detect numbered readings in headers, including Roman numerals."""
    assert reading_number_from_header("Reading 1") == 1
    assert reading_number_from_header("Reading 2") == 2
    assert reading_number_from_header("Reading I") == 1
    assert reading_number_from_header("Reading II") == 2
    assert reading_number_from_header("Reading III") is None
    assert reading_number_from_header("Reading One") == 1
    assert reading_number_from_header("Reading Two") == 2
    assert reading_number_from_header("Gospel") is None


def test_second_reading_selection() -> None:
    """Return only the second numbered reading."""
    sections = (
        ReadingSection(
            section_type=SectionType.READING,
            header="Reading 1",
            citations=(ScriptureCitation("Rom 1:1"),),
            text="",
            sequence=0,
        ),
        ReadingSection(
            section_type=SectionType.READING,
            header="Reading 2",
            citations=(ScriptureCitation("Rom 13:11"),),
            text="",
            sequence=1,
        ),
    )
    mass = _mass(sections)
    assert mass.second_reading() is not None
    assert mass.second_reading().citations[0].display == "Rom 13:11"


def test_roman_numeral_readings_selection() -> None:
    """Resolve Reading I and Reading II headers accurately."""
    sections = (
        ReadingSection(
            section_type=SectionType.READING,
            header="Reading I",
            citations=(ScriptureCitation("Isaiah 52:7-10"),),
            text="",
            sequence=0,
        ),
        ReadingSection(
            section_type=SectionType.READING,
            header="Reading II",
            citations=(ScriptureCitation("Hebrews 1:1-6"),),
            text="",
            sequence=1,
        ),
    )
    mass = _mass(sections)
    first = mass.first_reading()
    second = mass.second_reading()
    assert first is not None
    assert first.citations[0].display == "Isaiah 52:7-10"
    assert second is not None
    assert second.citations[0].display == "Hebrews 1:1-6"
