# Proposed RentScope Backend API Contract (Temporary — For Team Alignment)

> **Status:** PROPOSED (not yet an agreed shared contract).  
> Created on the `feature/telegram-bot` branch because `README.md`,
> `docs/TEAM_CONTRACT.md`, `docs/api_contract.md`, and shared schemas were not
> present in the repository yet. Do not rename this file to
> `docs/api_contract.md` until all four team members agree on the schema.

## Endpoint

`POST /api/v1/analyze`  
(Configurable in the bot via `ANALYZE_ENDPOINT`.)

Content-Type: `application/json`

## Request Body

```json
{
  "text": "2-bedroom apartment in Bole, Addis Ababa. Monthly rent 25,000 ETB. Two bathrooms, furnished.",
  "channel": "telegram"
}
```

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `text` | string | Yes | Sanitized rental advertisement text (phone numbers and emails stripped by the bot). |
| `channel` | string | No | Defaults to `"telegram"`. |

## Success Response (`200 OK`)

All fields inside `property` and `market_stats`, plus `explanation`,
`confidence`, `reliability_note`, `warnings`, and `sources`, are **optional**.
The backend should return `null` (or omit the key) when information is unknown
rather than inventing values.

```json
{
  "verdict": "Fair Price",
  "property": {
    "property_type": "Apartment",
    "neighborhood": "Bole",
    "city": "Addis Ababa",
    "bedrooms": 2,
    "bathrooms": 2,
    "furnishing_status": "Furnished",
    "asking_rent_etb": 25000
  },
  "market_stats": {
    "median_rent_etb": 26000,
    "percentile_25_etb": 22000,
    "percentile_75_etb": 30000,
    "comparable_count": 24,
    "currency": "ETB",
    "sample_period": "Last 90 days"
  },
  "explanation": "Asking rent is inside the 25th–75th percentile range for comparable listings.",
  "confidence": "High",
  "reliability_note": "Based on deduplicated public listings.",
  "warnings": [],
  "sources": [],
  "is_mock": false
}
```

### Supported `verdict` values

Canonical values:
- `"Good Deal"`
- `"Fair Price"`
- `"Overpriced"`
- `"Insufficient Data"`

The bot also accepts normalized aliases such as `"good_deal"`, `"fair_price"`,
`"fair"`, `"overpriced"`, and `"insufficient_data"`.

### Example `Insufficient Data` Response

```json
{
  "verdict": "Insufficient Data",
  "property": {
    "property_type": "Apartment",
    "neighborhood": "Akaki Kality",
    "bedrooms": 2,
    "asking_rent_etb": 18000
  },
  "market_stats": {
    "median_rent_etb": null,
    "percentile_25_etb": null,
    "percentile_75_etb": null,
    "comparable_count": 2,
    "currency": "ETB"
  },
  "explanation": "Fewer than the minimum number of comparable listings are available.",
  "confidence": "Low",
  "is_mock": false
}
```

## Error Responses

| HTTP Status | Expected Body | Bot Behavior |
| --- | --- | --- |
| `400` / `422` | `{"detail": "Human-readable reason"}` | Shows validation error to user. |
| `500`–`599` | Any | Shows "Analysis service unavailable" message. |
| Timeout / network error | — | Shows timeout / unavailable message. |
| Non-JSON / schema mismatch | — | Shows "Unexpected service response" message. |
