"""Price engine for RentScope using pandas/IQR outlier removal."""

from __future__ import annotations

from typing import Any

import pandas as pd

from api.schemas import DealItem, NeighborhoodStat, PriceStats, SampleSource

MIN_SAMPLES_FOR_VERDICT = 5


def filter_outliers(series: pd.Series) -> pd.Series:
    """Remove obvious typing errors/outliers via the IQR method when n >= 8."""
    clean = series.dropna().astype(float)
    clean = clean[(clean >= 2000) & (clean <= 5_000_000)]
    if len(clean) < 8:
        return clean
    q1 = clean.quantile(0.25)
    q3 = clean.quantile(0.75)
    iqr = q3 - q1
    if iqr <= 0:
        return clean
    lower = max(2000.0, q1 - 1.5 * iqr)
    upper = q3 + 1.5 * iqr
    filtered = clean[(clean >= lower) & (clean <= upper)]
    return filtered if len(filtered) >= 3 else clean


def compute_price_stats(listings: list[dict[str, Any]]) -> PriceStats:
    if not listings:
        return PriceStats(sample_count=0, confidence="insufficient")

    rents = pd.Series([r["asking_rent_etb"] for r in listings], dtype=float)
    filtered = filter_outliers(rents)
    n = len(filtered)

    if n < MIN_SAMPLES_FOR_VERDICT:
        return PriceStats(
            sample_count=n,
            median_etb=round(float(filtered.median()), 0) if n > 0 else None,
            p25_etb=round(float(filtered.quantile(0.25)), 0) if n > 0 else None,
            p75_etb=round(float(filtered.quantile(0.75)), 0) if n > 0 else None,
            min_etb=round(float(filtered.min()), 0) if n > 0 else None,
            max_etb=round(float(filtered.max()), 0) if n > 0 else None,
            confidence="insufficient",
        )

    confidence = "high" if n >= 20 else "medium" if n >= 10 else "low"
    return PriceStats(
        sample_count=n,
        median_etb=round(float(filtered.median()), 0),
        p25_etb=round(float(filtered.quantile(0.25)), 0),
        p75_etb=round(float(filtered.quantile(0.75)), 0),
        min_etb=round(float(filtered.min()), 0),
        max_etb=round(float(filtered.max()), 0),
        confidence=confidence,
    )


def evaluate_verdict(
    asking_rent_etb: float | None,
    stats: PriceStats,
) -> tuple[str, str, float | None]:
    if stats.sample_count < MIN_SAMPLES_FOR_VERDICT or stats.median_etb is None:
        return (
            "Insufficient Data",
            f"Not enough comparable listings ({stats.sample_count} found; need at least {MIN_SAMPLES_FOR_VERDICT}) to give a reliable fair-price verdict.",
            None,
        )

    if asking_rent_etb is None:
        return (
            "Insufficient Data",
            f"No asking rent was detected in the listing. Market median for {stats.sample_count} comparable listings is {int(stats.median_etb):,} ETB.",
            None,
        )

    diff_pct = round(((asking_rent_etb - stats.median_etb) / stats.median_etb) * 100.0, 1)

    if stats.p25_etb is not None and asking_rent_etb < stats.p25_etb:
        return (
            "Good Deal",
            f"{int(asking_rent_etb):,} ETB is below the 25th percentile ({int(stats.p25_etb):,} ETB) and {abs(diff_pct)}% below the median ({int(stats.median_etb):,} ETB) across {stats.sample_count} listings.",
            diff_pct,
        )

    if stats.p75_etb is not None and asking_rent_etb > stats.p75_etb:
        return (
            "Overpriced",
            f"{int(asking_rent_etb):,} ETB is above the 75th percentile ({int(stats.p75_etb):,} ETB) and {diff_pct}% above the median ({int(stats.median_etb):,} ETB) across {stats.sample_count} listings.",
            diff_pct,
        )

    return (
        "Fair Price",
        f"{int(asking_rent_etb):,} ETB falls within the typical market range ({int(stats.p25_etb or 0):,}–{int(stats.p75_etb or 0):,} ETB, median {int(stats.median_etb):,} ETB) across {stats.sample_count} listings.",
        diff_pct,
    )


def pick_sample_sources(listings: list[dict[str, Any]], limit: int = 5) -> list[SampleSource]:
    """Pick up to limit sample sources, prioritizing distinct sources first."""
    chosen: list[dict[str, Any]] = []
    seen_sources: set[str] = set()
    remainder: list[dict[str, Any]] = []

    for row in listings:
        src = str(row.get("source") or "unknown").strip()
        if src not in seen_sources and len(chosen) < limit:
            seen_sources.add(src)
            chosen.append(row)
        else:
            remainder.append(row)

    for row in remainder:
        if len(chosen) >= limit:
            break
        chosen.append(row)

    return [
        SampleSource(
            source=row.get("source") or "unknown",
            url=row.get("url"),
            date=row.get("listing_date"),
            rent_etb=float(row["asking_rent_etb"]),
            neighborhood=row.get("neighborhood"),
            bedrooms=row.get("bedrooms"),
        )
        for row in chosen
    ]


def build_neighborhood_stats(listings: list[dict[str, Any]]) -> list[NeighborhoodStat]:
    if not listings:
        return []
    df = pd.DataFrame(listings)
    if "neighborhood" not in df.columns:
        return []
    df = df[df["neighborhood"].notna() & (df["neighborhood"].astype(str).str.strip() != "")]
    results: list[NeighborhoodStat] = []
    for name, group in df.groupby("neighborhood"):
        filtered = filter_outliers(group["asking_rent_etb"])
        if len(filtered) < 3:
            continue
        results.append(
            NeighborhoodStat(
                neighborhood=str(name),
                sample_count=int(len(filtered)),
                median_etb=round(float(filtered.median()), 0),
                p25_etb=round(float(filtered.quantile(0.25)), 0),
                p75_etb=round(float(filtered.quantile(0.75)), 0),
            )
        )
    results.sort(key=lambda x: x.sample_count, reverse=True)
    return results


def find_top_deals(listings: list[dict[str, Any]], limit: int = 5) -> list[DealItem]:
    if not listings:
        return []
    df = pd.DataFrame(listings)
    if "neighborhood" not in df.columns:
        return []
    deals: list[DealItem] = []
    for (nb, br), group in df.groupby(["neighborhood", "bedrooms"], dropna=False):
        if pd.isna(nb) or len(group) < MIN_SAMPLES_FOR_VERDICT:
            continue
        filtered = filter_outliers(group["asking_rent_etb"])
        if len(filtered) < MIN_SAMPLES_FOR_VERDICT:
            continue
        median = float(filtered.median())
        if median <= 0:
            continue
        for _, row in group.iterrows():
            rent = float(row["asking_rent_etb"])
            discount = round(((median - rent) / median) * 100.0, 1)
            if discount >= 15.0 and rent >= 2000:
                deals.append(
                    DealItem(
                        property_type=None if pd.isna(row.get("property_type")) else str(row.get("property_type")),
                        neighborhood=str(nb),
                        bedrooms=None if pd.isna(br) else int(br),
                        asking_rent_etb=round(rent, 0),
                        market_median_etb=round(median, 0),
                        discount_percent=discount,
                        source=str(row.get("source") or "unknown"),
                        url=None if pd.isna(row.get("url")) else str(row.get("url")),
                        date=None if pd.isna(row.get("listing_date")) else str(row.get("listing_date")),
                    )
                )
    deals.sort(key=lambda d: d.discount_percent, reverse=True)
    return deals[:limit]
