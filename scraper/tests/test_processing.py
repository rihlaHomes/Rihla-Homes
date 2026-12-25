"""Unit tests for PII scrubbing, cleaning, price normalization, filtering, and deduplication."""

from __future__ import annotations

from scraper.processing.cleaner import clean_text, detect_language
from scraper.processing.deduplicator import DedupCandidate, deduplicate
from scraper.processing.filters import is_addis_residential_rental
from scraper.processing.pii_scrubber import has_possible_leaked_phone, scrub_pii
from scraper.processing.price_normalizer import normalize_price


def test_scrub_ethiopian_phone_variants():
    text = (
        "2BR apartment in Bole for rent, 45,000 ETB/month.\n"
        "Call 0911223344 or +251 912-34-56-78 or 09 44 36 59 59 or 0712345678.\n"
        "Office landline: 011 551 2345\n"
        "Email: broker.example@gmail.com\n"
        "Telegram: @ErmiTE5959 https://t.me/some_broker\n"
        "Contact :- Ermi the Ethiopia\n"
        "Owner: Abebe Kebede\n"
    )
    res = scrub_pii(text)
    assert not has_possible_leaked_phone(res.text), res.text
    assert "0911223344" not in res.text
    assert "912-34-56-78" not in res.text
    assert "09 44 36 59 59" not in res.text
    assert "0712345678" not in res.text
    assert "011 551 2345" not in res.text
    assert "broker.example@gmail.com" not in res.text
    assert "@ErmiTE5959" not in res.text
    assert "t.me/some_broker" not in res.text
    assert "Ermi the Ethiopia" not in res.text
    assert "Abebe Kebede" not in res.text
    # Ensure rental details stay intact
    assert "2BR apartment in Bole for rent, 45,000 ETB/month" in res.text
    assert res.total_redacted >= 6


def test_scrub_preserves_amharic_and_neighborhoods():
    text = (
        "በቦሌ 2 መኝታ ቤት አፓርታማ ለኪራይ፣ ዋጋ 65,000 ብር። "
        "ስልክ፡ 0911-22-33-44 ባለቤት፡ ዳዊት ተስፋዬ"
    )
    res = scrub_pii(text)
    assert "0911-22-33-44" not in res.text
    assert "ዳዊት ተስፋዬ" not in res.text
    assert "በቦሌ 2 መኝታ ቤት አፓርታማ ለኪራይ" in res.text
    assert "65,000 ብር" in res.text


def test_clean_text_preserves_meaning_and_amharic():
    raw = "  Spacious   appartments  for rent  in Bole  ,   2 bedroms  ,  65,000  ብር !!!\r\n\r\n\r\n  Negociable  "
    cleaned = clean_text(raw)
    assert "apartment" in cleaned
    assert "bedroom" in cleaned
    assert "negotiable" in cleaned.lower()
    assert "ብር" in cleaned
    assert "   " not in cleaned
    assert "\n\n\n" not in cleaned


def test_language_detection_ignores_placeholders():
    assert detect_language("በቦሌ የሚከራይ 2 መኝታ አፓርታማ [PHONE_REMOVED] [NAME_REMOVED]") == "am"
    assert detect_language("Modern 2 bedroom apartment for rent in Bole [PHONE_REMOVED]") == "en"
    assert detect_language("2BR Apartment in ቦሌ for rent, 55,000 ብር per month") == "mixed"


def test_price_normalization_strict_etb():
    p1 = normalize_price("Modern 2BR in Bole, 45,000 ETB / month")
    assert p1.price_etb == 45000
    assert p1.price_period == "monthly"
    assert p1.price_status == "normalized_etb"

    p2 = normalize_price("አፓርታማ 85k birr በወር")
    assert p2.price_etb == 85000
    assert p2.price_status == "normalized_etb"

    p3 = normalize_price("Furnished apartment in Kazanchis, 120,000 ብር")
    assert p3.price_etb == 120000
    assert p3.price_status == "normalized_etb"

    p4 = normalize_price("Luxury villa $2,500/month in Old Airport")
    assert p4.price_etb is None
    assert p4.price_status == "non_etb_currency"

    p5 = normalize_price("2BR condo in Ayat. Price: 50 negotiable")
    assert p5.price_etb is None
    assert p5.price_status == "ambiguous_currency"

    p6 = normalize_price("Nice apartment in CMC, call for price")
    assert p6.price_etb is None
    assert p6.price_status == "not_found"

    # Real-world Telegram format: "Price (ETB):250,000"
    p7 = normalize_price("🏡 RENT\n💰 Price (ETB):250,000\n📍 Area:Summit")
    assert p7.price_etb == 250000
    assert p7.price_status == "normalized_etb"

    # Real-world broker format without colon: "Price 180,000 negotiable"
    p8 = normalize_price("FOR RENT G+3 house Price 180,000 negotiable")
    assert p8.price_etb is None
    assert p8.price_status == "ambiguous_currency"


def test_filters_residential_addis_rentals():
    keep, _ = is_addis_residential_rental(
        "Modern 2BR apartment for rent in Bole, 55,000 ETB/month"
    )
    assert keep

    keep, reason = is_addis_residential_rental(
        "🏡 SALE🏡 Price (ETB): 24,000,000 Area: Bole Type: Apartment 2BR"
    )
    assert not keep and reason == "sale_listing"

    keep, reason = is_addis_residential_rental(
        "Spacious office space for rent around Kazanchis, 80,000 ETB"
    )
    assert not keep and reason == "commercial_non_residential"

    keep, reason = is_addis_residential_rental(
        "3 bedroom house for rent in Hawassa, 30,000 ETB"
    )
    assert not keep and reason == "outside_addis_ababa"

    keep, _ = is_addis_residential_rental(
        "በሲኤምሲ የሚከራይ 2 መኝታ ኮንዶሚኒየም አፓርታማ ዋጋ 45,000 ብር"
    )
    assert keep


def test_deduplication_catches_broker_repost_and_fuzzy_edit():
    c1 = DedupCandidate(
        listing_id="a1",
        source_name="tg_ch1",
        source_url="https://t.me/ch1/100",
        source_post_id="100",
        posted_date="2026-12-01T10:00:00Z",
        redacted_text="Modern 3 bedroom apartment for rent in Bole Atlas, 150sqm, elevator, backup generator, reserve water tank, 110,000 ETB monthly. Call [PHONE_REMOVED]",
        price_etb=110000,
    )
    # Exact repost with different URL and broker contact placeholder
    c2 = DedupCandidate(
        listing_id="a2",
        source_name="tg_ch2",
        source_url="https://t.me/ch2/255",
        source_post_id="255",
        posted_date="2026-12-02T12:00:00Z",
        redacted_text="Modern 3 bedroom apartment for rent in Bole Atlas, 150sqm, elevator, backup generator, reserve water tank, 110,000 ETB monthly. Call [PHONE_REMOVED] [NAME_REMOVED]",
        price_etb=110000,
    )
    # Slightly edited repost
    c3 = DedupCandidate(
        listing_id="a3",
        source_name="website_x",
        source_url="https://example.com/prop/9",
        source_post_id="9",
        posted_date="2026-12-03T08:00:00Z",
        redacted_text="Modern 3 bedroom apartment for rent in Bole Atlas 150sqm with elevator, backup generator and reserve water tank, 110,000 ETB monthly.",
        price_etb=110000,
    )
    # Distinct listing at different price in same area
    c4 = DedupCandidate(
        listing_id="a4",
        source_name="website_x",
        source_url="https://example.com/prop/10",
        source_post_id="10",
        posted_date="2026-12-03T09:00:00Z",
        redacted_text="Modern 3 bedroom apartment for rent in Bole Atlas, 150sqm, elevator, backup generator, reserve water tank, 165,000 ETB monthly.",
        price_etb=165000,
    )

    res = deduplicate([c1, c2, c3, c4])
    assert "a1" in res.kept_ids
    assert "a2" not in res.kept_ids
    assert "a3" not in res.kept_ids
    assert "a4" in res.kept_ids
    assert res.stats["dropped_exact_text_hash"] == 1
    assert res.stats["dropped_fuzzy_repost"] == 1
    assert res.group_sizes[res.decisions["a1"].dedup_group_id] == 3

