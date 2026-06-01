from __future__ import annotations

import _bootstrap  # noqa: F401

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.database import SessionLocal, init_db
from app.models.classification import Classification
from app.models.email import Email
from app.services.classification_service import ClassificationService


def classify_dataset(reclassify_all: bool) -> None:
    """Run classification before evaluation."""
    service = ClassificationService()
    with SessionLocal() as db:
        if reclassify_all:
            email_ids = list(db.scalars(select(Email.id).order_by(Email.id.asc())))
            for email_id in email_ids:
                service.classify_email(db=db, email_id=email_id)
        else:
            service.classify_pending_emails(db=db)


def collect_stats() -> dict:
    """Collect aggregate metrics for all emails and evaluation subset."""
    with SessionLocal() as db:
        emails = list(db.scalars(select(Email).order_by(Email.id.asc())))
        classifications = list(
            db.scalars(
                select(Classification)
                .options(selectinload(Classification.category), selectinload(Classification.email))
                .order_by(Classification.id.asc())
            )
        )

    source_counter = Counter(item.source for item in classifications)
    category_counter = Counter(item.category_name for item in classifications if item.category_name)
    manual_review_count = category_counter.get(settings.manual_review_category_name, 0)
    total_classifications = len(classifications)
    manual_review_ratio = (
        round(manual_review_count / total_classifications, 4)
        if total_classifications > 0
        else 0.0
    )

    evaluated_rows = [
        {
            "email_id": item.email_id,
            "true_label": item.email.ground_truth_category,
            "predicted_label": item.category_name,
            "source": item.source,
        }
        for item in classifications
        if item.email is not None
        and item.email.ground_truth_category is not None
        and item.category_name is not None
    ]

    labels = sorted(
        {
            row["true_label"]
            for row in evaluated_rows
            if row["true_label"] is not None
        }
        | {
            row["predicted_label"]
            for row in evaluated_rows
            if row["predicted_label"] is not None
        }
    )

    confusion_matrix = build_confusion_matrix(rows=evaluated_rows, labels=labels)
    per_class_metrics = build_per_class_metrics(confusion_matrix=confusion_matrix, labels=labels)
    accuracy = build_accuracy(rows=evaluated_rows)
    confusion_summary = build_confusion_summary(confusion_matrix=confusion_matrix, labels=labels)

    return {
        "total_emails": len(emails),
        "total_classifications": total_classifications,
        "evaluated_email_count": len(evaluated_rows),
        "source_counts": dict(source_counter),
        "category_counts": dict(category_counter),
        "manual_review_count": manual_review_count,
        "manual_review_ratio": manual_review_ratio,
        "accuracy": accuracy,
        "per_class_metrics": per_class_metrics,
        "confusion_matrix": confusion_matrix,
        "confusion_summary": confusion_summary,
    }


def build_accuracy(rows: list[dict]) -> float | None:
    """Calculate simple accuracy on all evaluable emails."""
    if not rows:
        return None
    correct = sum(1 for row in rows if row["true_label"] == row["predicted_label"])
    return round(correct / len(rows), 4)


def build_confusion_matrix(rows: list[dict], labels: list[str]) -> dict[str, dict[str, int]]:
    """Build a nested confusion matrix keyed by true label and predicted label."""
    matrix = {
        true_label: {predicted_label: 0 for predicted_label in labels}
        for true_label in labels
    }
    for row in rows:
        matrix[row["true_label"]][row["predicted_label"]] += 1
    return matrix


def build_per_class_metrics(
    confusion_matrix: dict[str, dict[str, int]],
    labels: list[str],
) -> dict[str, dict[str, float | int]]:
    """Calculate precision, recall and F1 for each category."""
    metrics: dict[str, dict[str, float | int]] = {}
    for label in labels:
        tp = confusion_matrix[label][label]
        fp = sum(confusion_matrix[true_label][label] for true_label in labels if true_label != label)
        fn = sum(confusion_matrix[label][pred] for pred in labels if pred != label)
        support = sum(confusion_matrix[label].values())

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (
            2 * precision * recall / (precision + recall)
            if (precision + recall) > 0
            else 0.0
        )
        metrics[label] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": support,
        }
    return metrics


def build_confusion_summary(
    confusion_matrix: dict[str, dict[str, int]],
    labels: list[str],
) -> list[dict[str, str | int]]:
    """Return non-zero off-diagonal confusion entries for compact reporting."""
    summary: list[dict[str, str | int]] = []
    for true_label in labels:
        for predicted_label in labels:
            if true_label == predicted_label:
                continue
            count = confusion_matrix[true_label][predicted_label]
            if count > 0:
                summary.append(
                    {
                        "true_label": true_label,
                        "predicted_label": predicted_label,
                        "count": count,
                    }
                )
    summary.sort(key=lambda item: (-int(item["count"]), str(item["true_label"]), str(item["predicted_label"])))
    return summary


def print_stats(stats: dict) -> None:
    """Print a readable evaluation summary."""
    print("Classification Evaluation Summary")
    print("=" * 48)
    print(f"Total emails: {stats['total_emails']}")
    print(f"Total classifications: {stats['total_classifications']}")
    print(f"Evaluated emails: {stats['evaluated_email_count']}")
    print(f"Manual review count: {stats['manual_review_count']}")
    print(f"Manual review ratio: {stats['manual_review_ratio']}")
    print(f"Accuracy: {stats['accuracy']}")

    print("\nSource counts:")
    for key, value in sorted(stats["source_counts"].items()):
        print(f"  {key}: {value}")

    print("\nCategory counts:")
    for key, value in sorted(stats["category_counts"].items()):
        print(f"  {key}: {value}")

    print("\nPer-class metrics:")
    for label, metric in stats["per_class_metrics"].items():
        print(
            f"  {label}: precision={metric['precision']}, "
            f"recall={metric['recall']}, f1={metric['f1']}, support={metric['support']}"
        )

    print("\nConfusion summary:")
    if not stats["confusion_summary"]:
        print("  No off-diagonal confusion entries.")
    else:
        for item in stats["confusion_summary"]:
            print(
                f"  true={item['true_label']} -> predicted={item['predicted_label']}: {item['count']}"
            )


def export_json(stats: dict, output_path: Path) -> None:
    """Export the full evaluation result as JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(stats, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def export_csv(stats: dict, output_path: Path) -> None:
    """Export summary, per-class metrics and confusion entries to CSV."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rows: list[list[str | int | float | None]] = []

    summary_metrics = {
        "total_emails": stats["total_emails"],
        "total_classifications": stats["total_classifications"],
        "evaluated_email_count": stats["evaluated_email_count"],
        "manual_review_count": stats["manual_review_count"],
        "manual_review_ratio": stats["manual_review_ratio"],
        "accuracy": stats["accuracy"],
    }
    for key, value in summary_metrics.items():
        rows.append(["summary", key, "", value])

    for key, value in sorted(stats["source_counts"].items()):
        rows.append(["source_count", key, "", value])

    for key, value in sorted(stats["category_counts"].items()):
        rows.append(["category_count", key, "", value])

    for label, metric in stats["per_class_metrics"].items():
        for metric_name, metric_value in metric.items():
            rows.append(["per_class", label, metric_name, metric_value])

    for item in stats["confusion_summary"]:
        rows.append(
            [
                "confusion",
                item["true_label"],
                item["predicted_label"],
                item["count"],
            ]
        )

    with output_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(["section", "name", "subkey", "value"])
        writer.writerows(rows)


def main() -> None:
    """Run the evaluation workflow from the command line."""
    parser = argparse.ArgumentParser(description="Evaluate classification results on the local dataset.")
    parser.add_argument(
        "--reclassify-all",
        action="store_true",
        help="Re-run classification for every email before collecting statistics.",
    )
    parser.add_argument(
        "--export-json",
        type=Path,
        default=None,
        help="Optional JSON export path.",
    )
    parser.add_argument(
        "--export-csv",
        type=Path,
        default=None,
        help="Optional CSV export path.",
    )
    args = parser.parse_args()

    init_db()
    classify_dataset(reclassify_all=args.reclassify_all)
    stats = collect_stats()
    print_stats(stats)

    if args.export_json is not None:
        export_json(stats, args.export_json)
        print(f"\nJSON exported to: {args.export_json}")

    if args.export_csv is not None:
        export_csv(stats, args.export_csv)
        print(f"CSV exported to: {args.export_csv}")


if __name__ == "__main__":
    main()
