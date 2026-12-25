"""Telegram message formatting for RentScope (HTML parse mode)."""

from __future__ import annotations

import html
import re

from app.models import AnalysisResult, PropertyListing, SearchResults, Verdict

TELEGRAM_MAX_MESSAGE_LENGTH = 4096

PROCESSING_MESSAGE = (
    "⏳ <b>Analyzing your rental advertisement...</b>\n"
    "Please wait a moment while RentScope checks comparable listings."
)

PRIVACY_REDACTION_NOTE = (
    "🔒 <i>Privacy note: phone numbers or email addresses were removed before analysis.</i>"
)

EMPTY_MESSAGE_ERROR = (
    "⚠️ <b>Empty message</b>\n"
    "Please send a rental advertisement containing details like property type, "
    "neighborhood, and monthly rent.\n\n"
    "Type /help to see examples."
)

NON_TEXT_MESSAGE_ERROR = (
    "📝 <b>Please send text</b>\n"
    "RentScope currently analyzes rental advertisements sent as text messages.\n"
    "Copy or type the listing details and send them here, or tap /help for examples."
)

BACKEND_UNAVAILABLE_ERROR = (
    "🔌 <b>Analysis service unavailable</b>\n"
    "RentScope could not reach the analysis backend right now. "
    "Please try again in a few moments."
)

BACKEND_TIMEOUT_ERROR = (
    "⏱️ <b>Request timed out</b>\n"
    "The analysis service took too long to respond. "
    "Please try sending the advertisement again shortly."
)

INVALID_RESPONSE_ERROR = (
    "⚠️ <b>Unexpected service response</b>\n"
    "The analysis service returned data in an unexpected format, so RentScope "
    "could not display a reliable result. Please try again later."
)

UNEXPECTED_ERROR = (
    "❌ <b>Something went wrong</b>\n"
    "An unexpected error occurred while processing your message. "
    "Please try again later."
)

_VERDICT_DISPLAY: dict[Verdict, tuple[str, str]] = {
    Verdict.GOOD_DEAL: ("🟢", "Good Deal"),
    Verdict.FAIR_PRICE: ("🟡", "Fair Price"),
    Verdict.OVERPRICED: ("🔴", "Overpriced"),
    Verdict.INSUFFICIENT_DATA: ("⚪", "Insufficient Data"),
}

_MOCK_BANNER = (
    "⚠️ <b>MOCK DATA — ILLUSTRATIVE ONLY</b>\n"
    "<i>Simulated response for bot testing. Not real rental-market analysis.</i>"
)


def _esc(value: str) -> str:
    return html.escape(value, quote=False)


def _format_money(amount: float, currency: str = "ETB") -> str:
    if amount.is_integer():
        return f"{int(amount):,} {_esc(currency)}"
    return f"{amount:,.2f} {_esc(currency)}"


def build_welcome_message(*, is_mock: bool = False) -> str:
    """Build the /start welcome message."""
    lines = [
        "🏠 <b>Welcome to RentScope</b>",
        "<i>Rental Discovery &amp; Market Intelligence for Addis Ababa, Ethiopia</i>",
        "",
        "RentScope helps you <b>discover real rental homes</b> across Addis Ababa and "
        "<b>check whether an asking rent is reasonable</b> based on comparable listings.",
        "",
        "<b>Choose what you want to do below:</b>",
        "• 🏠 <b>Find a Home</b> — step-by-step filter by neighborhood, budget &amp; bedrooms",
        "• 🔍 <b>Search Rentals</b> — ask naturally (e.g., <i>apartments in Bole under 25,000 ETB</i>)",
        "• 💰 <b>Analyze Rental Price</b> — paste any ad to check Good Deal / Fair Price / Overpriced",
        "• ℹ️ <b>How It Works</b> — quick guide &amp; tips",
        "",
        "<i>Tip: You can also paste any rental advert or search request directly at any time.</i>",
    ]
    if is_mock:
        lines.extend(["", _MOCK_BANNER])
    return "\n".join(lines)


def build_how_it_works_message() -> str:
    """Build the interactive How It Works explanation."""
    return "\n".join(
        [
            "ℹ️ <b>How RentScope Works</b>",
            "",
            "1️⃣ <b>Discover Homes:</b> Tap <b>🏠 Find a Home</b> or type what you need "
            "(e.g., <code>Show me all apartments in Bole under 50,000 ETB</code>). "
            "RentScope searches all cleaned public listings and lets you browse every match.",
            "",
            "2️⃣ <b>Check Fair Rent:</b> Tap <b>💰 Analyze Rental Price</b> or paste any "
            "rental advert in English, Amharic, or mixed text. We compare it against "
            "comparable homes and return:",
            "• 🟢 <b>Good Deal</b> — below the 25th percentile",
            "• 🟡 <b>Fair Price</b> — inside the typical 25th–75th percentile range",
            "• 🔴 <b>Overpriced</b> — above the 75th percentile",
            "• ⚪ <b>Insufficient Data</b> — too few comparable listings to judge honestly",
            "",
            "3️⃣ <b>Verified Sources &amp; Privacy:</b> Listings come from public Ethiopian "
            "rental sites and public Telegram channels with personal phone numbers removed.",
        ]
    )


def build_analyze_prompt_message() -> str:
    """Prompt the user to paste an advertisement for fair-price analysis."""
    return "\n".join(
        [
            "💰 <b>Analyze a Rental Price</b>",
            "",
            "Paste any residential rental advertisement (English, Amharic, or mixed) "
            "and I will check if the asking rent is fair.",
            "",
            "<b>Example:</b>",
            "<code>2-bedroom apartment in Bole, Addis Ababa. Monthly rent 25,000 ETB. "
            "Two bathrooms, furnished.</code>",
        ]
    )


def build_search_prompt_message() -> str:
    """Prompt the user to enter a natural-language rental search."""
    return "\n".join(
        [
            "🔍 <b>Search Addis Ababa Rentals</b>",
            "",
            "Tell me what you are looking for in plain English or Amharic — or tap a "
            "quick search below:",
            "",
            "<b>Examples:</b>",
            "• <code>Show me all apartments in Bole under 25,000 ETB</code>",
            "• <code>2 bedroom furnished apartment in Kazanchis</code>",
            "• <code>ቦሌ 2 መኝታ ቤት 50,000 ብር በታች</code>",
        ]
    )


def build_find_neighborhood_prompt() -> str:
    return (
        "🏠 <b>Find a Home — Step 1 of 3</b>\n\n"
        "Which <b>neighborhood</b> in Addis Ababa are you looking in?"
    )


def build_find_budget_prompt(neighborhood: str | None) -> str:
    area = _esc(neighborhood) if neighborhood else "All Addis Ababa"
    return (
        f"🏠 <b>Find a Home — Step 2 of 3</b>\n"
        f"📍 Area: <b>{area}</b>\n\n"
        "What is your <b>maximum monthly budget</b> (ETB)?"
    )


def build_find_bedrooms_prompt(neighborhood: str | None, max_rent: int | None) -> str:
    area = _esc(neighborhood) if neighborhood else "All Addis Ababa"
    budget_str = f"Under {max_rent:,} ETB" if max_rent else "Any budget"
    return (
        f"🏠 <b>Find a Home — Step 3 of 3</b>\n"
        f"📍 Area: <b>{area}</b> · 💸 Budget: <b>{budget_str}</b>\n\n"
        "How many <b>bedrooms</b> do you need?"
    )


def build_cancelled_message() -> str:
    return (
        "✖️ <b>Action cancelled</b>\n"
        "Tap <b>🏠 Main Menu</b> below or send any rental message whenever you are ready."
    )


def build_help_message(*, is_mock: bool = False) -> str:
    """Build the /help usage guide."""
    lines = [
        "ℹ️ <b>How to use RentScope</b>",
        "",
        "Just send a rental advertisement as a normal text message "
        "(English, Amharic, or mixed).",
        "",
        "<b>For best results, include:</b>",
        "• Property type (apartment, condominium, house, studio)",
        "• Neighborhood in Addis Ababa (e.g., Bole, Kazanchis, Yeka, Sarbet)",
        "• Bedrooms and bathrooms",
        "• Furnishing status (furnished / unfurnished / semi-furnished)",
        "• Asking monthly rent (ETB)",
        "",
        "<b>Example message:</b>",
        "<code>2-bedroom apartment in Bole, Addis Ababa. Monthly rent 25,000 ETB. "
        "Two bathrooms, furnished.</code>",
        "",
        "<b>Privacy:</b> Please avoid sending personal phone numbers or IDs. "
        "RentScope automatically strips detected phone numbers and emails before analysis.",
        "",
        "<b>Commands:</b>",
        "• /start — Welcome message",
        "• /help — Show this guide",
        "• /about — About RentScope",
    ]
    if is_mock:
        lines.extend(
            [
                "",
                _MOCK_BANNER,
                "<i>Mock test keywords:</i> <code>good deal</code> / <code>18,000</code>, "
                "<code>bole</code> / <code>25,000</code>, <code>overpriced</code> / "
                "<code>60,000</code>, <code>partial</code> / <code>sarbet</code>, "
                "or <code>insufficient</code>.",
            ]
        )
    return "\n".join(lines)


def build_about_message() -> str:
    """Build the /about project overview."""
    return "\n".join(
        [
            "🏙️ <b>About RentScope</b>",
            "",
            "RentScope helps renters in Addis Ababa check whether an advertised "
            "monthly rent is fair, underpriced, or overpriced.",
            "",
            "<b>How it works:</b>",
            "1. You paste a rental listing into this Telegram bot.",
            "2. The RentScope backend extracts structured property details and "
            "compares the asking rent with comparable listings.",
            "3. You receive the verdict, market range (median, 25th–75th percentiles), "
            "sample size, and data confidence — or an honest <i>Insufficient Data</i> "
            "notice when coverage is too thin.",
            "",
            "Built for the <b>DevFest Addis 2026 Hackathon</b> (Shega × Hulugram × GDG Addis).",
        ]
    )


def build_invalid_ad_message(reason: str) -> str:
    """Format a user-friendly validation error message."""
    return (
        f"⚠️ <b>Could not analyze this message</b>\n{_esc(reason)}\n\n"
        "Example:\n"
        "<code>2-bedroom apartment in Bole, Addis Ababa. Monthly rent 25,000 ETB. "
        "Two bathrooms, furnished.</code>"
    )


def build_unknown_command_message() -> str:
    """Format a response for unrecognized slash commands."""
    return (
        "❓ I don't recognize that command.\n"
        "Send a rental advertisement as plain text, or use /help to see available commands."
    )


def build_analysis_message(
    result: AnalysisResult,
    *,
    redacted_contact_info: bool = False,
) -> str:
    """Format a structured AnalysisResult without inventing any missing fields."""
    emoji, verdict_label = _VERDICT_DISPLAY[result.verdict]
    currency = result.market_stats.currency or "ETB"

    sections: list[str] = []

    if result.is_mock:
        sections.append(_MOCK_BANNER)

    sections.append(f"{emoji} <b>RentScope Verdict: {_esc(verdict_label)}</b>")

    prop = result.property
    property_lines: list[str] = []
    if prop.property_type is not None:
        property_lines.append(f"• Type: <b>{_esc(prop.property_type)}</b>")
    if prop.neighborhood is not None:
        location = prop.neighborhood
        if prop.city is not None and prop.city.lower() not in location.lower():
            location = f"{location}, {prop.city}"
        property_lines.append(f"• Neighborhood: <b>{_esc(location)}</b>")
    elif prop.city is not None:
        property_lines.append(f"• City: <b>{_esc(prop.city)}</b>")
    if prop.bedrooms is not None:
        property_lines.append(f"• Bedrooms: <b>{prop.bedrooms}</b>")
    if prop.bathrooms is not None:
        property_lines.append(f"• Bathrooms: <b>{prop.bathrooms}</b>")
    if prop.furnishing_status is not None:
        property_lines.append(f"• Furnishing: <b>{_esc(prop.furnishing_status)}</b>")
    if prop.asking_rent_etb is not None:
        property_lines.append(
            f"• Asking rent: <b>{_format_money(prop.asking_rent_etb, currency)} / month</b>"
        )

    if property_lines:
        sections.append("<b>Property Details</b>\n" + "\n".join(property_lines))
    else:
        sections.append(
            "<b>Property Details</b>\n• <i>No structured property details were extracted.</i>"
        )

    stats = result.market_stats
    stats_lines: list[str] = []
    if stats.median_rent_etb is not None:
        stats_lines.append(
            f"• Comparable median: <b>{_format_money(stats.median_rent_etb, currency)}</b>"
        )
    if stats.percentile_25_etb is not None:
        stats_lines.append(
            f"• 25th percentile: <b>{_format_money(stats.percentile_25_etb, currency)}</b>"
        )
    if stats.percentile_75_etb is not None:
        stats_lines.append(
            f"• 75th percentile: <b>{_format_money(stats.percentile_75_etb, currency)}</b>"
        )
    if stats.comparable_count is not None:
        label = "listing" if stats.comparable_count == 1 else "listings"
        stats_lines.append(f"• Comparable listings: <b>{stats.comparable_count}</b> {label}")
    if stats.sample_period is not None and stats.sample_period.strip():
        stats_lines.append(f"• Sample window: {_esc(stats.sample_period.strip())}")

    if result.verdict == Verdict.INSUFFICIENT_DATA:
        insufficient_lines = [
            "<b>Market Comparison</b>",
            "A reliable price comparison cannot yet be made because there are not enough comparable listings matching this advertisement.",
        ]
        insufficient_lines.extend(stats_lines)
        sections.append("\n".join(insufficient_lines))
    elif stats_lines:
        sections.append("<b>Market Comparison</b>\n" + "\n".join(stats_lines))

    if result.explanation is not None:
        sections.append(f"<b>Explanation</b>\n{_esc(result.explanation)}")

    reliability_lines: list[str] = []
    if result.confidence is not None:
        reliability_lines.append(f"• Confidence: <b>{_esc(result.confidence)}</b>")
    if result.reliability_note is not None:
        reliability_lines.append(f"• {_esc(result.reliability_note)}")
    if reliability_lines:
        sections.append("<b>Data Reliability</b>\n" + "\n".join(reliability_lines))

    if result.warnings:
        warning_lines = [f"• {_esc(w.strip())}" for w in result.warnings if w and w.strip()]
        if warning_lines:
            sections.append("<b>Notes</b>\n" + "\n".join(warning_lines))

    if result.sources:
        source_lines: list[str] = []
        for s in result.sources[:5]:
            raw_s = s.strip()
            if not raw_s:
                continue
            url_match = re.search(r"\s*\((https?://[^)\s]+)\)\s*$", raw_s)
            if url_match:
                label = raw_s[: url_match.start()].strip()
                url = url_match.group(1).strip()
                safe_url = html.escape(url, quote=True)
                source_lines.append(
                    f'• {_esc(label)}\n  <a href="{safe_url}">🔗 View Original Listing</a>'
                )
            else:
                source_lines.append(f"• {_esc(raw_s)}")
        if source_lines:
            sections.append("<b>Sources</b>\n" + "\n".join(source_lines))

    if redacted_contact_info:
        sections.append(PRIVACY_REDACTION_NOTE)

    return _ensure_telegram_length("\n\n".join(sections))


def _ensure_telegram_length(text: str) -> str:
    """Keep formatted message under Telegram's 4096-character limit safely."""
    if len(text) <= TELEGRAM_MAX_MESSAGE_LENGTH:
        return text

    suffix = "\n\n<i>(Message truncated to fit Telegram length limits.)</i>"
    limit = TELEGRAM_MAX_MESSAGE_LENGTH - len(suffix)
    plain = html.unescape(re.sub(r"<[^>]+>", "", text))
    return html.escape(plain[:limit].rstrip(), quote=False) + suffix


_SOURCE_LABELS: dict[str, str] = {
    "jiji_et": "Jiji Ethiopia",
    "realethio": "RealEthio",
    "tg_livingethio": "Telegram (@livingethio)",
    "tg_kiray_bet": "Telegram (@kiray_bet)",
    "tg_ermitheethiopia": "Telegram (@ermitheethiopia)",
    "tg_addishome": "Telegram (@addishome)",
    "tg_addis_property": "Telegram (@addis_property)",
}


def _friendly_source(source: str) -> str:
    key = (source or "").strip().lower()
    if key in _SOURCE_LABELS:
        return _SOURCE_LABELS[key]
    if key.startswith("tg_"):
        return f"Telegram (@{key[3:]})"
    return source.strip() or "Public listing"


def _format_filter_summary(applied_filters: dict[str, object]) -> str:
    parts: list[str] = []
    if applied_filters.get("neighborhood"):
        parts.append(f"📍 {_esc(str(applied_filters['neighborhood']))}")
    if applied_filters.get("property_type"):
        parts.append(f"🏠 {_esc(str(applied_filters['property_type']).title())}")
    if applied_filters.get("bedrooms") is not None:
        br = applied_filters["bedrooms"]
        parts.append("🛏️ Studio" if br == 0 else f"🛏️ {br} BR")
    elif applied_filters.get("min_bedrooms") is not None:
        parts.append(f"🛏️ {applied_filters['min_bedrooms']}+ BR")
    if applied_filters.get("furnishing_status"):
        parts.append(f"🛋️ {_esc(str(applied_filters['furnishing_status']).title())}")
    if applied_filters.get("min_rent") is not None:
        parts.append(f"💰 From {int(float(str(applied_filters['min_rent']))):,} ETB")
    if applied_filters.get("max_rent") is not None:
        parts.append(f"💸 Under {int(float(str(applied_filters['max_rent']))):,} ETB")
    return " · ".join(parts) if parts else "All Addis Ababa rentals"


def build_no_matches_message(applied_filters: dict[str, object]) -> str:
    """Clearly explain 0 search matches (distinct from Insufficient Data)."""
    summary = _format_filter_summary(applied_filters)
    return (
        "🔍 <b>No matching properties found</b>\n"
        f"<i>Filters: {summary}</i>\n\n"
        "No listings in our current dataset matched all of those criteria. "
        "Try increasing your budget, choosing <b>All Addis Ababa</b>, or removing the bedroom filter."
    )


def build_search_header_message(results: SearchResults) -> str:
    """Summary banner shown above each page of matching properties."""
    start_idx = results.offset + 1
    end_idx = results.offset + len(results.results)
    summary = _format_filter_summary(results.applied_filters)
    label = "property" if results.total == 1 else "properties"
    lines = [
        f"🏠 <b>Found {results.total:,} matching {label}</b>",
        f"<i>Filters: {summary}</i>",
        f"Showing <b>{start_idx}–{end_idx}</b> of <b>{results.total:,}</b> · sorted lowest to highest rent",
    ]
    if results.is_mock:
        lines.append(_MOCK_BANNER)
    return "\n".join(lines)


def build_property_card_message(
    item: PropertyListing,
    *,
    index: int,
    total: int,
) -> str:
    """Format one attractive property card with clickable original listing link below."""
    prop_type = (item.property_type or "Rental Home").strip().title()
    location = item.neighborhood or "Addis Ababa"
    if item.city and item.city.lower() not in location.lower():
        location = f"{location}, {item.city}"

    lines = [
        f"<b>{index}/{total} · 🏠 {_esc(prop_type)} in {_esc(location)}</b>",
        f"💰 <b>{_format_money(item.asking_rent_etb, 'ETB')} / month</b>",
    ]

    details: list[str] = []
    if item.bedrooms is not None:
        details.append("Studio" if item.bedrooms == 0 else f"{item.bedrooms} BR")
    if item.bathrooms is not None:
        details.append(f"{item.bathrooms} Bath")
    if item.furnishing_status:
        details.append(_esc(item.furnishing_status.title()))
    if details:
        lines.append(" · ".join(details))

    meta_parts = [f"Source: {_esc(_friendly_source(item.source))}"]
    if item.listing_date:
        meta_parts.append(_esc(str(item.listing_date)[:10]))
    lines.append(f"<i>{' · '.join(meta_parts)}</i>")

    if item.url and item.url.startswith(("http://", "https://")):
        safe_url = html.escape(item.url.strip(), quote=True)
        lines.append(f'<a href="{safe_url}">🔗 View Original Listing</a>')

    return "\n".join(lines)
