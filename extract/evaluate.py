"""Evaluate RentScope AI Extraction accuracy on a JSONL labeled dataset.

Usage (from repository root):
    python -m extract.evaluate
    python -m extract.evaluate --dataset extract/eval_data/real_ads_50.jsonl --provider gemini
    python -m extract.evaluate --report-out extract/eval_reports/latest.json

Expected JSONL row format:
    {
      "id": "ad-01",
      "language": "en" | "am" | "mixed",
      "text": "...",
      "expected": {
        "property_type": "Apartment" | null,
        "neighborhood": "Bole" | null,
        "city": "Addis Ababa" | null,
        "bedrooms": 2 | null,
        "bathrooms": 2 | null,
        "furnishing_status": "Furnished" | null,
        "asking_rent_etb": 25000 | null
      }
    }
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional

from extract.config import ExtractionSettings, load_settings
from extract.extractor import ListingExtractor

EVAL_FIELDS: tuple[str, ...] = (
    "property_type",
    "neighborhood",
    "city",
    "bedrooms",
    "bathrooms",
    "furnishing_status",
    "asking_rent_etb",
)

DEFAULT_DATASET = Path(__file__).parent / "eval_data" / "seed_ads_50.jsonl"


@dataclass
class FieldStats:
    total: int = 0
    correct: int = 0
    hallucinated: int = 0  # expected null, predicted non-null
    missed: int = 0  # expected non-null, predicted null
    wrong_value: int = 0  # both non-null, values differ

    @property
    def accuracy(self) -> float:
        return (self.correct / self.total * 100.0) if self.total else 0.0


def _values_match(field: str, expected: Any, predicted: Any) -> bool:
    if expected is None and predicted is None:
        return True
    if expected is None or predicted is None:
        return False
    if field == "asking_rent_etb":
        try:
            return abs(float(expected) - float(predicted)) < 1e-2
        except (TypeError, ValueError):
            return False
    if field in {"bedrooms", "bathrooms"}:
        try:
            return int(expected) == int(predicted)
        except (TypeError, ValueError):
            return False
    return str(expected).strip().lower() == str(predicted).strip().lower()


def load_dataset(path: Path) -> list[dict[str, Any]]:
    """Load JSONL evaluation rows from disk."""
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, raw in enumerate(handle, start=1):
            stripped = raw.strip()
            if not stripped:
                continue
            row = json.loads(stripped)
            if "text" not in row or "expected" not in row:
                raise ValueError(f"{path}:{line_no} must include 'text' and 'expected' keys.")
            rows.append(row)
    return rows


async def evaluate_dataset(
    rows: list[dict[str, Any]],
    extractor: ListingExtractor,
    *,
    concurrency: int = 4,
) -> dict[str, Any]:
    """Run extractor over all dataset rows and compute accuracy & error breakdown."""
    semaphore = asyncio.Semaphore(max(1, concurrency))

    async def _run_one(row: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], str, list[str], str]:
        async with semaphore:
            result = await extractor.extract_async(row["text"])
            return row, result.to_property_details_dict(), result.language, result.warnings, result.provider

    outcomes = await asyncio.gather(*(_run_one(row) for row in rows))

    field_stats: dict[str, FieldStats] = {field: FieldStats() for field in EVAL_FIELDS}
    lang_totals: dict[str, int] = defaultdict(int)
    lang_correct: dict[str, int] = defaultdict(int)
    lang_detect_total = 0
    lang_detect_correct = 0
    lang_mismatches: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []
    perfect_records = 0
    providers_used: set[str] = set()
    has_synthetic_seed = any(bool(row.get("is_synthetic_seed")) for row in rows)

    for row, predicted, pred_lang, warnings, provider in outcomes:
        providers_used.add(provider)
        expected = row["expected"]
        lang = row.get("language", "unknown")
        if lang != "unknown":
            lang_detect_total += 1
            if pred_lang == lang:
                lang_detect_correct += 1
            else:
                lang_mismatches.append(
                    {"id": row.get("id"), "expected": lang, "predicted": pred_lang, "text": row["text"]}
                )
        record_all_correct = True
        record_errors: list[dict[str, Any]] = []

        for field in EVAL_FIELDS:
            exp_val = expected.get(field)
            pred_val = predicted.get(field)
            stats = field_stats[field]
            stats.total += 1
            lang_totals[lang] += 1

            if _values_match(field, exp_val, pred_val):
                stats.correct += 1
                lang_correct[lang] += 1
            else:
                record_all_correct = False
                if exp_val is None and pred_val is not None:
                    kind = "hallucination"
                    stats.hallucinated += 1
                elif exp_val is not None and pred_val is None:
                    kind = "missing"
                    stats.missed += 1
                else:
                    kind = "wrong_value"
                    stats.wrong_value += 1
                record_errors.append(
                    {
                        "field": field,
                        "kind": kind,
                        "expected": exp_val,
                        "predicted": pred_val,
                    }
                )

        if record_all_correct:
            perfect_records += 1
        else:
            mismatches.append(
                {
                    "id": row.get("id"),
                    "language": lang,
                    "text": row["text"],
                    "errors": record_errors,
                    "warnings": warnings,
                }
            )

    total_fields = sum(s.total for s in field_stats.values())
    total_correct = sum(s.correct for s in field_stats.values())
    total_hallucinated = sum(s.hallucinated for s in field_stats.values())
    total_missed = sum(s.missed for s in field_stats.values())
    total_wrong = sum(s.wrong_value for s in field_stats.values())

    return {
        "total_ads": len(rows),
        "is_synthetic_seed": has_synthetic_seed,
        "providers_used": sorted(providers_used),
        "model": extractor.settings.model or None,
        "overall_field_accuracy_pct": round((total_correct / total_fields * 100.0) if total_fields else 0.0, 2),
        "perfect_record_count": perfect_records,
        "perfect_record_pct": round((perfect_records / len(rows) * 100.0) if rows else 0.0, 2),
        "totals": {
            "fields": total_fields,
            "correct": total_correct,
            "hallucinated": total_hallucinated,
            "missed": total_missed,
            "wrong_value": total_wrong,
        },
        "by_field": {
            field: {**asdict(stats), "accuracy_pct": round(stats.accuracy, 2)}
            for field, stats in field_stats.items()
        },
        "by_language": {
            lang: {
                "fields": lang_totals[lang],
                "correct": lang_correct[lang],
                "accuracy_pct": round((lang_correct[lang] / lang_totals[lang] * 100.0) if lang_totals[lang] else 0.0, 2),
            }
            for lang in sorted(lang_totals)
        },
        "language_detection": {
            "total": lang_detect_total,
            "correct": lang_detect_correct,
            "accuracy_pct": round((lang_detect_correct / lang_detect_total * 100.0) if lang_detect_total else 0.0, 2),
            "mismatches": lang_mismatches,
        },
        "mismatches": mismatches,
    }


def print_report(report: dict[str, Any], *, max_mismatches: int = 15) -> None:
    """Print a concise human-readable accuracy report."""
    print("\n=== RentScope AI Extraction Evaluation ===")
    if report["is_synthetic_seed"]:
        print(
            "NOTE: Dataset contains synthetic seed ads (is_synthetic_seed=true).\n"
            "      Replace with 50 real anonymized public ads for final submission accuracy."
        )
    print(f"Ads evaluated:       {report['total_ads']}")
    print(f"Provider(s):         {', '.join(report['providers_used'])} (model: {report['model']})")
    print(f"Overall field acc:   {report['overall_field_accuracy_pct']:.2f}% ({report['totals']['correct']}/{report['totals']['fields']})")
    print(f"Exact-all-7 ads:     {report['perfect_record_pct']:.2f}% ({report['perfect_record_count']}/{report['total_ads']})")
    print(
        f"Errors breakdown:    hallucinated={report['totals']['hallucinated']}, "
        f"missed={report['totals']['missed']}, wrong_value={report['totals']['wrong_value']}"
    )

    print("\nBy field:")
    for field, stats in report["by_field"].items():
        print(
            f"  - {field:<18} {stats['accuracy_pct']:6.2f}% "
            f"(halluc={stats['hallucinated']}, miss={stats['missed']}, wrong={stats['wrong_value']})"
        )

    print("\nBy language:")
    for lang, stats in report["by_language"].items():
        print(f"  - {lang:<8} {stats['accuracy_pct']:6.2f}% ({stats['correct']}/{stats['fields']})")

    ld = report.get("language_detection")
    if ld and ld["total"]:
        print(f"\nLanguage detection:  {ld['accuracy_pct']:.2f}% ({ld['correct']}/{ld['total']})")
        for lm in ld["mismatches"][:5]:
            print(f"  [{lm['id']}] expected={lm['expected']!r}, predicted={lm['predicted']!r} | {lm['text']}")

    mismatches = report["mismatches"]
    if not mismatches:
        print("\nMismatches: None (100% exact match).")
        return

    print(f"\nMismatches ({len(mismatches)} ads):")
    for item in mismatches[:max_mismatches]:
        print(f"  [{item['id']}] ({item['language']}) {item['text']}")
        for err in item["errors"]:
            print(
                f"     • {err['field']} ({err['kind']}): "
                f"expected={err['expected']!r}, predicted={err['predicted']!r}"
            )
    if len(mismatches) > max_mismatches:
        print(f"  ... and {len(mismatches) - max_mismatches} more (use --report-out to inspect all).")


def _build_settings(provider_override: Optional[str]) -> ExtractionSettings:
    settings = load_settings()
    if provider_override is None:
        return settings
    if provider_override == "heuristic":
        return ExtractionSettings(
            provider="heuristic",
            model="heuristic-v1",
            timeout=settings.timeout,
            enable_cache=False,
        )
    if provider_override != settings.provider:
        raise SystemExit(
            f"Requested --provider {provider_override!r}, but configured env resolved to "
            f"{settings.provider!r}. Set the matching API key and LLM_PROVIDER in extract/.env."
        )
    return settings


def main(argv: Optional[list[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Evaluate RentScope AI Extraction accuracy.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET, help="Path to JSONL dataset.")
    parser.add_argument("--provider", type=str, default=None, help="Optional override (e.g. heuristic).")
    parser.add_argument("--concurrency", type=int, default=4, help="Max concurrent requests.")
    parser.add_argument("--report-out", type=Path, default=None, help="Optional JSON output report path.")
    args = parser.parse_args(argv)

    rows = load_dataset(args.dataset)
    settings = _build_settings(args.provider)
    extractor = ListingExtractor(settings=settings)
    report = asyncio.run(evaluate_dataset(rows, extractor, concurrency=args.concurrency))
    print_report(report)

    if args.report_out is not None:
        args.report_out.parent.mkdir(parents=True, exist_ok=True)
        args.report_out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nSaved full JSON report to {args.report_out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

