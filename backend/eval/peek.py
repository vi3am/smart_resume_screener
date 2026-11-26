"""Component scores for the DEV postings only. Refuses the test posting."""
import argparse
import sys
from pathlib import Path

from app.services.scoring import score_cv
from eval.dataset import format_dataset_identity, load, validate
from eval.metrics import precision_at_k, reciprocal_rank


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        required=True,
        help="evaluation dataset directory (required; e.g. eval/data/synthetic_v1)",
    )
    parser.add_argument("--review-file", help="review CSV filename inside the dataset directory")
    parser.add_argument("--review-status-file", help="review-status JSON filename inside the dataset directory")
    parser.add_argument("postings", nargs="*", help="dev posting IDs to inspect (default: all dev postings)")
    args = parser.parse_args()

    data_dir = args.data_dir.resolve()
    ds = load(data_dir, args.review_file, args.review_status_file)
    errors, _ = validate(ds)
    if errors:
        print("Dataset is not valid:", *errors[:5], sep="\n  ")
        return 1
    print(
        format_dataset_identity(
            data_dir,
            dataset_version=ds.dataset_version,
            schema_version=ds.schema_version,
            as_of=ds.as_of,
            postings_count=len(ds.postings),
            profiles_count=len(ds.cvs),
            pairs_count=len(ds.labels),
            review_file=ds.review_file,
            review_status_file=ds.review_status_file,
        )
    )
    dev = ds.split["dev"]
    wanted = args.postings or dev
    for pid in wanted:
        if pid not in dev:
            print(f"Refusing {pid}: it is not a dev posting. The test posting is looked at once, at the end.")
            return 1
    for pid in wanted:
        posting, rel = ds.postings[pid], ds.relevant(pid)
        rows = sorted(((score_cv(posting, text, as_of=ds.as_of), cv_id)
                       for cv_id, text in ds.cvs.items()),
                      key=lambda row: (-row[0].overall, row[1]))
        print(f"\n{pid} {posting['title']}  ({len(rel)} relevant)")
        print("rank  cv     label overall skills   exp   edu   sem   missing")
        for i, (r, cv_id) in enumerate(rows, 1):
            lab = "1" if cv_id in rel else "0"
            print(f"{i:>4}  {cv_id}  {lab:>5} {r.overall:7.1f} {r.skills:6.1f} "
                  f"{r.experience:5.1f} {r.education:5.1f} {r.semantic:5.1f}   "
                  f"{', '.join(r.missing_skills)}")
        ranked = [cv_id for _, cv_id in rows]
        print(f"P@5 = {precision_at_k(ranked, rel):.2f}   RR = {reciprocal_rank(ranked, rel):.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())