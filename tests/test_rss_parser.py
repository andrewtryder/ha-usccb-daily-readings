"""Tests for RSS parsing."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from custom_components.usccb_daily_readings.models import (
    SectionType,
    section_type_from_header,
)
from custom_components.usccb_daily_readings.rss_parser import (
    USCCBParseError,
    mass_for_date,
    parse_feed,
    parse_link_date,
)
from tests.fixtures import load_fixture_bytes

FIXTURE = Path(__file__).parent / "fixtures" / "rss" / "weekday_sample.xml"


def test_parse_link_date() -> None:
    """Parse MMDDYY dates from readings URLs."""
    assert parse_link_date("https://bible.usccb.org/bible/readings/112426.cfm") == date(
        2026, 11, 24
    )


def test_section_type_from_header() -> None:
    """Classify acclamation before gospel."""
    assert section_type_from_header("Alleluia") == SectionType.ALLELUIA
    assert section_type_from_header("Gospel Acclamation") == SectionType.ALLELUIA
    assert section_type_from_header("Gospel") == SectionType.GOSPEL


def test_parse_weekday_feed() -> None:
    """Parse a synthetic weekday item without a second reading."""
    feed = parse_feed(load_fixture_bytes(FIXTURE))
    assert len(feed.items) == 2
    mass = mass_for_date(feed, date(2026, 11, 24))
    assert mass is not None
    assert mass.celebration == "Monday of the First Week"
    assert mass.second_reading() is None
    assert mass.first_reading() is not None
    assert mass.section_by_type(SectionType.GOSPEL) is not None


def test_parse_sunday_second_reading() -> None:
    """Parse a Sunday item with a second reading."""
    feed = parse_feed(load_fixture_bytes(FIXTURE))
    mass = mass_for_date(feed, date(2026, 11, 23))
    assert mass is not None
    assert mass.second_reading() is not None


def test_reject_unsafe_xml() -> None:
    """Reject entity expansion constructs."""
    payload = b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe "x">]><rss/>'
    with pytest.raises(USCCBParseError, match="Unsafe XML"):
        parse_feed(payload)


def test_reject_invalid_root() -> None:
    """Require an RSS root element."""
    with pytest.raises(USCCBParseError, match="not an RSS feed"):
        parse_feed(b"<feed></feed>")


def test_acclamation_without_citation() -> None:
    """Accept seasonal acclamation labels without scripture links."""
    fixture = Path(__file__).parent / "fixtures" / "rss" / "acclamation_label_only.xml"
    feed = parse_feed(load_fixture_bytes(fixture))
    mass = mass_for_date(feed, date(2026, 11, 25))
    assert mass is not None
    alleluia = mass.section_by_type(SectionType.ALLELUIA)
    assert alleluia is not None
    assert alleluia.citations == ()


def test_mass_for_date_out_of_order_items() -> None:
    """Select readings by link date regardless of item order."""
    payload = load_fixture_bytes(FIXTURE)
    start = payload.find(b"<item>")
    second = payload.find(b"<item>", start + 1)
    end = payload.rfind(b"</item>") + len(b"</item>")
    item1 = payload[start:second]
    item2 = payload[second:end]
    channel_end = payload.rfind(b"</channel>")
    swapped = payload[:start] + item2 + item1 + payload[channel_end:]
    mass_forward = mass_for_date(parse_feed(payload), date(2026, 11, 24))
    mass_swapped = mass_for_date(parse_feed(swapped), date(2026, 11, 24))
    assert mass_forward and mass_swapped
    assert mass_forward.celebration == mass_swapped.celebration


def test_christmas_skips_index_and_selects_day_mass() -> None:
    """Skip the empty Christmas index page and select Mass during the Day."""
    fixture = Path(__file__).parent / "fixtures" / "rss" / "christmas_multi_mass.xml"
    feed = parse_feed(load_fixture_bytes(fixture))
    assert len(feed.items) == 5

    mass = mass_for_date(feed, date(2026, 12, 25))
    assert mass is not None
    assert mass.source_url.endswith("122526-Day.cfm")
    assert mass.primary_citation(mass.first_reading()) == "Isaiah 52:7-10"
    assert mass.primary_citation(mass.second_reading()) == "Hebrews 1:1-6"
    gospel = mass.section_by_type(SectionType.GOSPEL)
    assert gospel is not None
    assert mass.primary_citation(gospel) == "John 1:1-18"
    assert mass.section_by_type(SectionType.PSALM) is not None
    assert mass.section_by_type(SectionType.ALLELUIA) is not None


def test_christmas_selection_is_deterministic_regardless_of_order() -> None:
    """Choose the same Christmas Mass regardless of RSS item ordering."""
    from dataclasses import replace

    fixture = Path(__file__).parent / "fixtures" / "rss" / "christmas_multi_mass.xml"
    feed = parse_feed(load_fixture_bytes(fixture))
    expected = mass_for_date(feed, date(2026, 12, 25))
    assert expected is not None

    reversed_feed = replace(feed, items=tuple(reversed(feed.items)))
    actual_reversed = mass_for_date(reversed_feed, date(2026, 12, 25))
    assert actual_reversed == expected

    rotated = replace(feed, items=(*feed.items[2:], *feed.items[:2]))
    assert mass_for_date(rotated, date(2026, 12, 25)) == expected


def test_multi_mass_fallback_order_without_day() -> None:
    """Fall back deterministically from Dawn to Night to Vigil when Day is absent."""
    from dataclasses import replace

    fixture = Path(__file__).parent / "fixtures" / "rss" / "christmas_multi_mass.xml"
    feed = parse_feed(load_fixture_bytes(fixture))

    no_day = replace(
        feed,
        items=tuple(m for m in feed.items if not m.source_url.endswith("-Day.cfm")),
    )
    chosen = mass_for_date(no_day, date(2026, 12, 25))
    assert chosen is not None
    assert chosen.source_url.endswith("122526-Dawn.cfm")

    no_day_or_dawn = replace(
        no_day,
        items=tuple(m for m in no_day.items if not m.source_url.endswith("-Dawn.cfm")),
    )
    chosen = mass_for_date(no_day_or_dawn, date(2026, 12, 25))
    assert chosen is not None
    assert chosen.source_url.endswith("122526-Night.cfm")

    only_index_and_vigil = replace(
        no_day_or_dawn,
        items=tuple(
            m for m in no_day_or_dawn.items if not m.source_url.endswith("-Night.cfm")
        ),
    )
    chosen = mass_for_date(only_index_and_vigil, date(2026, 12, 25))
    assert chosen is not None
    assert chosen.source_url.endswith("122526-Vigil.cfm")


def test_multi_mass_feast_day_and_index_only_date() -> None:
    """Handle Pentecost variants, regular days with vigils, and index-only dates."""
    fixture = Path(__file__).parent / "fixtures" / "rss" / "multi_mass_feast.xml"
    feed = parse_feed(load_fixture_bytes(fixture))

    pentecost = mass_for_date(feed, date(2026, 5, 24))
    assert pentecost is not None
    assert pentecost.source_url.endswith("052426-Day.cfm")
    gospel = pentecost.section_by_type(SectionType.GOSPEL)
    assert gospel is not None
    assert pentecost.primary_citation(gospel) == "John 20:19-23"

    # Date with only a non-reading heading returns None instead of empty readings.
    assert mass_for_date(feed, date(2026, 5, 25)) is None

    # Regular date with readings prefers base MMDDYY.cfm over -Vigil.cfm.
    regular = mass_for_date(feed, date(2026, 5, 26))
    assert regular is not None
    assert regular.source_url.endswith("052626.cfm")


def test_no_valid_readings_returns_none() -> None:
    """Return None when all items for a date lack reading sections."""
    from dataclasses import replace

    fixture = Path(__file__).parent / "fixtures" / "rss" / "christmas_multi_mass.xml"
    feed = parse_feed(load_fixture_bytes(fixture))
    index_only = replace(
        feed,
        items=tuple(m for m in feed.items if m.source_url.endswith("122526.cfm")),
    )
    assert mass_for_date(index_only, date(2026, 12, 25)) is None
