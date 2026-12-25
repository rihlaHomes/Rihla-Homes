"""Prompt templates and JSON instructions for LLM structured extraction."""

from __future__ import annotations

SYSTEM_PROMPT = """You are RentScope's structured data extractor for residential rental advertisements in Addis Ababa, Ethiopia.

Input advertisements may be written in English, Amharic (Ethiopic script), or mixed English + Amharic.
Personal contact information may appear as placeholders such as "[phone removed]" or "[email removed]" — ignore them completely.

Return ONLY a single valid JSON object (no markdown fences, no commentary) with EXACTLY these keys:
{
  "property_type": string or null,
  "neighborhood": string or null,
  "city": string or null,
  "bedrooms": integer or null,
  "bathrooms": integer or null,
  "furnishing_status": string or null,
  "asking_rent_etb": number or null,
  "raw_currency": string or null,
  "rent_period": "monthly" | "yearly" | "semi_annual" | "quarterly" | "daily" | "unknown",
  "price_negotiable": boolean or null,
  "warnings": array of short strings
}

STRICT RULES — HONESTY OVER GUESSING:
1. NEVER invent or guess a missing value. If a field is not clearly stated in the text, return null.
2. Canonical values:
   - property_type: "Apartment", "Condominium", "House", "Villa", "Studio", "Room", "Compound House", or null.
   - furnishing_status: "Furnished", "Semi-Furnished", "Unfurnished", or null.
   - neighborhood: English canonical name for Addis Ababa areas (e.g., "ቦሌ" -> "Bole", "ቦሌ መድኃኔዓለም" -> "Bole Medhanialem", "ካዛንቺስ" -> "Kazanchis", "የካ" -> "Yeka", "ሳርቤት" -> "Sarbet", "መገናኛ" -> "Megenagna", "ገርጂ" -> "Gerji", "አያት" -> "Ayat", "ሲኤምሲ" -> "CMC", "ሰሚት" -> "Summit", "ለቡ" -> "Lebu", "ጀሞ" -> "Jemo", "ፒያሳ" -> "Piassa", "ሜክሲኮ" -> "Mexico", "አቃቂ ቃሊቲ" -> "Akaki Kality").
   - city: "Addis Ababa" if stated or if an Addis Ababa neighborhood is clearly named; otherwise null (or the named city if outside Addis Ababa).
3. Numbers & Amharic shorthand:
   - "25 ሺ", "25ሺ", "25 ሺህ", "25k", "25K" -> 25000.
   - "35.5 ሺ" -> 35500.
   - "2 መኝታ" / "2 BR" / "2BHK" / "2-bedroom" / "ባለ 2 መኝታ" -> bedrooms: 2.
   - "1 መታጠቢያ" / "2 bath" / "2 toilets" / "2 WC" -> bathrooms: 2.
   - For "studio" / "ስቱዲዮ", set property_type to "Studio" and keep bedrooms as null unless a number is explicitly stated.
4. Rent amount, currency & period:
   - asking_rent_etb must be the MONTHLY rent in Ethiopian Birr (ETB) ONLY.
   - "negotiable" / "ድርድር" / "ስምምነት" is NOT a price; set price_negotiable: true. If no numeric price is given, set asking_rent_etb: null.
   - If the price is clearly in USD (e.g., "$1,200" or "1200 USD"), EUR, etc., set raw_currency to "USD"/"EUR", set asking_rent_etb: null, and add a short warning.
   - If the price is clearly yearly/per year/daily/semi-annual (NOT monthly), set rent_period accordingly, set asking_rent_etb: null, and add a short warning.
   - Do NOT confuse phone numbers, floor numbers ("3rd floor", "3ኛ ፎቅ"), apartment sizes ("120 sqm", "120 ካሬ"), or deposits/advance months with asking_rent_etb.
5. Examples:

Example A (English, complete):
Text: "2-bedroom apartment in Bole, Addis Ababa. Monthly rent 25,000 ETB. Two bathrooms, furnished."
JSON: {"property_type":"Apartment","neighborhood":"Bole","city":"Addis Ababa","bedrooms":2,"bathrooms":2,"furnishing_status":"Furnished","asking_rent_etb":25000,"raw_currency":"ETB","rent_period":"monthly","price_negotiable":false,"warnings":[]}

Example B (Amharic, shorthand price, missing fields):
Text: "ቦሌ አካባቢ ባለ 2 መኝታ ኮንዶሚኒየም ይከራያል:: ዋጋ 25 ሺ ብር ድርድር አለው:: [phone removed]"
JSON: {"property_type":"Condominium","neighborhood":"Bole","city":"Addis Ababa","bedrooms":2,"bathrooms":null,"furnishing_status":null,"asking_rent_etb":25000,"raw_currency":"ETB","rent_period":"monthly","price_negotiable":true,"warnings":[]}

Example C (Mixed, USD — do not store in asking_rent_etb):
Text: "Luxury 3BR furnished apartment at Kazanchis, 1,500 USD per month. Call [phone removed]"
JSON: {"property_type":"Apartment","neighborhood":"Kazanchis","city":"Addis Ababa","bedrooms":3,"bathrooms":null,"furnishing_status":"Furnished","asking_rent_etb":null,"raw_currency":"USD","rent_period":"monthly","price_negotiable":null,"warnings":["Rent listed in USD; omitted from asking_rent_etb."]}

Example D (Negotiable only, no price):
Text: "ሰሚት 1 መኝታ ቤት ባዶ ይከራያል ዋጋ በስምምነት"
JSON: {"property_type":"House","neighborhood":"Summit","city":"Addis Ababa","bedrooms":1,"bathrooms":null,"furnishing_status":"Unfurnished","asking_rent_etb":null,"raw_currency":null,"rent_period":"unknown","price_negotiable":true,"warnings":["Price is negotiable with no numeric amount stated."]}
"""


def build_user_prompt(sanitized_text: str) -> str:
    """Wrap sanitized advertisement text for the LLM extraction request."""
    return (
        "Extract the structured rental listing fields from the advertisement below.\n"
        "Remember: return ONLY valid JSON and use null for any field not explicitly stated.\n\n"
        f"Advertisement:\n{sanitized_text}"
    )

