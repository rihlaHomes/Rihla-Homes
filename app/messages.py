"""Telegram message formatting for RentScope (HTML parse mode)."""

from __future__ import annotations

import html
import re

from app.models import AnalysisResult, Verdict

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
        "<i>Rental-market intelligence for Addis Ababa, Ethiopia</i>",
        "",
        "Paste any residential rental advertisement and I will check how its "
        "asking rent compares with comparable listings:",
        "• 🟢 <b>Good Deal</b> — below typical market range",
        "• 🟡 <b>Fair Price</b> — within typical market range",
        "• 🔴 <b>Overpriced</b> — above typical market range",
        "• ⚪ <b>Insufficient Data</b> — not enough comparable listings yet",
        "",
        "<b>Try sending:</b>",
        "<code>2-bedroom apartment in Bole, Addis Ababa. Monthly rent 25,000 ETB. "
        "Two bathrooms, furnished.</code>",
        "",
        "Commands: /help · /about",
    ]
    if is_mock:
        lines.extend(["", _MOCK_BANNER])
    return "\n".join(lines)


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
        source_lines = [f"• {_esc(s.strip())}" for s in result.sources if s and s.strip()]
        if source_lines:
            sections.append("<b>Sources</b>\n" + "\n".join(source_lines[:5]))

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
