"""Evaluation harness.

  python -m eval.run            dev postings (the ones you tune on, so these numbers are optimistic)
  python -m eval.run --final    the test posting: logged, and refused if it was already evaluated
"""
import argparse
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from app.services.scoring import DEFAULT_WEIGHTS
from eval.components import compute
from eval.config import (
    DATASET_VERSION,
    EVALUATOR_VERSION,
    SCORING_METHOD_VERSION,
)
from eval.dataset import (
    DATA_DIR,
    evaluation_readiness_reasons,
    format_dataset_identity,
    load,
    resolve_review_files,
    validate,
)
from eval.fingerprint import dataset_fingerprint as shared_dataset_fingerprint
from eval.metrics import expected_random_metrics, precision_at_k, rank_by_score, reciprocal_rank

RESULTS = Path(__file__).parent / "results"
TEST_LOG = RESULTS / "test_runs.log"
TOP_K = 5
REPORT_K = (3, 5)


def combine(comps, weights):
    total = sum(weights.values())
    return {cv: sum(weights[k] * getattr(r, k) for k in weights) / total for cv, r in comps.items()}


def ablations():
    out = {}
    for name, w in ablation_configs().items():
        out[name] = lambda c, w=w: combine(c, w)
    return out


def ablation_configs():
    out = {}
    for drop in DEFAULT_WEIGHTS:
        w = {k: (0.0 if k == drop else v) for k, v in DEFAULT_WEIGHTS.items()}
        out[f"hybrid_without_{drop}"] = w
    return out


def git_commit():
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def sha256_files(paths):
    """Hash named input files in a stable order without exposing their contents."""
    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda item: str(item)):
        digest.update(str(path.name).encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def dataset_fingerprint(data_dir, review_file=None, review_status_file=None):
    review_file, review_status_file = resolve_review_files(
        data_dir, review_file, review_status_file
    )
    return shared_dataset_fingerprint(data_dir, review_file, review_status_file)


def scorer_fingerprint():
    from app.services import scoring

    return hashlib.sha256(Path(scoring.__file__).read_bytes()).hexdigest()


def package_version(name):
    try:
        return version(name)
    except PackageNotFoundError:
        return "unknown"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--final", action="store_true", help="evaluate the test posting (logged)")
    ap.add_argument("--again", action="store_true", help="allow a repeat test run (also logged)")
    ap.add_argument(
        "--output",
        type=Path,
        help="write the JSON report here instead of replacing the default latest report",
    )
    ap.add_argument(
        "--data-dir",
        type=Path,
        required=True,
        help="evaluation dataset directory (required; e.g. eval/data/synthetic_v1)",
    )
    ap.add_argument(
        "--review-file",
        help="review CSV filename inside the dataset directory (defaults to the manifest-declared review file, e.g. labels_review_template.csv)",
    )
    ap.add_argument(
        "--review-status-file",
        help="review-status JSON filename inside the dataset directory",
    )
    args = ap.parse_args()

    data_dir = args.data_dir.resolve()
    try:
        ds = load(data_dir, args.review_file, args.review_status_file)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"Could not load selected evaluation inputs: {exc}")
        return 1
    errors, _ = validate(ds)
    if errors:
        print("Dataset is not valid:", *errors[:5], sep="\n  ")
        return 1

    split = "test" if args.final else "dev"
    pids = ds.split[split]
    readiness_reasons = evaluation_readiness_reasons(ds)

    if args.final and readiness_reasons:
        print("Final evaluation blocked: the dataset is not ready for confirmatory reporting.")
        for reason in readiness_reasons:
            print(f"  limitation: {reason}")
        print("Resolve and document these limitations, then rerun the final evaluation.")
        return 1

    test_log = TEST_LOG if data_dir == DATA_DIR.resolve() else data_dir / "test_runs.log"
    has_previous_test_run = (
        args.final and test_log.exists() and bool(test_log.read_text(encoding="utf-8").strip())
    )
    if has_previous_test_run and not args.again:
        print(f"This dataset's test split was already evaluated ({test_log}).")
        print("A repeat counts as tuning on the test set. Use --again only if you will report it.")
        return 1
    if args.final and args.again:
        print(
            "WARNING: --again authorizes another final test run; "
            "it will be logged and must be reported as test-set reuse."
        )

    comps = compute(ds, pids)
    methods = {
        "skill_overlap": lambda c: {cv: r.skills for cv, r in c.items()},
        "semantic_only": lambda c: {cv: r.semantic for cv, r in c.items()},
        "hybrid": lambda c: combine(c, DEFAULT_WEIGHTS),
        **ablations(),
    }

    results = {"random (exact expectation)": {}}
    for pid in pids:
        candidate_ids, relevant = sorted(comps[pid]), ds.relevant(pid)
        p_at_3, _ = expected_random_metrics(candidate_ids, relevant, REPORT_K[0])
        p_at_5, expected_rr = expected_random_metrics(candidate_ids, relevant, REPORT_K[1])
        results["random (exact expectation)"][pid] = {
            "p@3": p_at_3,
            "p@5": p_at_5,
            "rr": expected_rr,
        }
    top_k = {}
    for name, fn in methods.items():
        results[name] = {}
        top_k[name] = {}
        for pid in pids:
            ranked, rel = rank_by_score(fn(comps[pid])), ds.relevant(pid)
            results[name][pid] = {
                f"p@{k}": precision_at_k(ranked, rel, k)
                for k in REPORT_K
            }
            results[name][pid]["rr"] = reciprocal_rank(ranked, rel)
            top_k[name][pid] = [
                {"cv_id": cv_id, "relevant": cv_id in rel}
                for cv_id in ranked[:TOP_K]
            ]

    evaluation_status = "exploratory" if readiness_reasons else "ready for reporting"
    print(
        format_dataset_identity(
            data_dir,
            dataset_version=ds.dataset_version or DATASET_VERSION,
            schema_version=ds.schema_version or "legacy",
            as_of=ds.as_of,
            postings_count=len(ds.postings),
            profiles_count=len(ds.cvs),
            pairs_count=len(ds.labels),
            review_file=ds.review_file,
            review_status_file=ds.review_status_file,
        )
    )
    print(
        f"split={split}  evaluation_status={evaluation_status}  "
        f"commit={git_commit()}  as_of={ds.as_of}  weights={DEFAULT_WEIGHTS}"
    )
    for reason in readiness_reasons:
        print(f"  limitation: {reason}")
    for pid in pids:
        n_rel = len(ds.relevant(pid))
        print(f"  {pid} {ds.postings[pid]['title']}: {n_rel} relevant of {len(ds.cvs)}, "
              f"P@3 ceiling {min(3, n_rel) / 3:.2f}, "
              f"P@5 ceiling {min(5, n_rel) / 5:.2f}")
    header = f"{'method':<26}" + "".join(
        f"{pid + ' P@3':>9}{pid + ' P@5':>9}{pid + ' RR':>8}" for pid in pids
    ) + f"{'meanP@3':>9}{'meanP@5':>9}{'MRR':>7}"
    print("\n" + header)
    for name, per in results.items():
        cells = "".join(
            f"{per[pid]['p@3']:9.2f}{per[pid]['p@5']:9.2f}{per[pid]['rr']:8.2f}"
            for pid in pids
        )
        mean_p3 = sum(per[pid]["p@3"] for pid in pids) / len(pids)
        mean_p5 = sum(per[pid]["p@5"] for pid in pids) / len(pids)
        mrr = sum(per[pid]["rr"] for pid in pids) / len(pids)
        print(f"{name:<26}{cells}{mean_p3:9.2f}{mean_p5:9.2f}{mrr:7.2f}")

    if args.output:
        output_path = args.output
    elif data_dir == DATA_DIR.resolve():
        output_path = RESULTS / f"{split}_latest.json"
    else:
        output_path = data_dir / "results" / f"{split}_latest.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    repo_root = Path(__file__).resolve().parents[2]
    try:
        reported_directory = data_dir.resolve().relative_to(repo_root).as_posix()
    except ValueError:
        reported_directory = data_dir.name
    payload = {
        "split": split,
        "commit": git_commit(),
        "dataset": {
            "directory": reported_directory,
            "version": (
                json.loads((data_dir / "manifest.json").read_text(encoding="utf-8")).get(
                    "dataset_version", ds.dataset_version or DATASET_VERSION
                )
                if (data_dir / "manifest.json").exists()
                else (ds.dataset_version or DATASET_VERSION)
            ),
            "schema_version": ds.schema_version or "legacy",
            "experience_reference_date": str(ds.as_of),
            "review_file": ds.review_file,
            "review_status_file": ds.review_status_file,
            "sha256": shared_dataset_fingerprint(
                data_dir, ds.review_file, ds.review_status_file
            ),
            "postings": sorted(ds.postings),
            "resume_ids": sorted(ds.cvs),
        },
        "evaluator": {
            "version": EVALUATOR_VERSION,
            "source_sha256": sha256_files([Path(__file__), Path(__file__).parent / "metrics.py"]),
            "random_seed": None,
            "random_baseline": "exact expectation; no sampling",
        },
        "scoring_method": {
            "version": SCORING_METHOD_VERSION,
            "source_sha256": scorer_fingerprint(),
            "semantic_model": "sentence-transformers/all-MiniLM-L6-v2",
            "sentence_transformers_version": package_version("sentence-transformers"),
        },
        "experiment": {
            "split": split,
            "job_ids": list(pids),
            "job_level_split": True,
            "weights": DEFAULT_WEIGHTS,
            "ablations": ablation_configs(),
            "metrics": ["precision@3", "precision@5", "reciprocal_rank", "mean_reciprocal_rank"],
            "as_of": str(ds.as_of),
        },
        "as_of": str(ds.as_of), "weights": DEFAULT_WEIGHTS,
        "evaluation_status": evaluation_status,
        "readiness_reasons": readiness_reasons,
        "postings": {pid: {"title": ds.postings[pid]["title"], "n_relevant": len(ds.relevant(pid))} for pid in pids},
        "results": results,
        "macro_average": {
            name: {
                "p@3": sum(row["p@3"] for row in per.values()) / len(per),
                "p@5": sum(row["p@5"] for row in per.values()) / len(per),
                "mrr": sum(row["rr"] for row in per.values()) / len(per),
            }
            for name, per in results.items()
        },
        "top_k": top_k,
    }
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nWrote {output_path}")
    if args.final:
        hybrid = results["hybrid"]
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with open(test_log, "a", encoding="utf-8") as fh:
            fh.write(f"{stamp}\t{git_commit()}\t{json.dumps(DEFAULT_WEIGHTS)}\t"
                    f"hybrid P@5={sum(v['p@5'] for v in hybrid.values()) / len(hybrid):.3f} "
                    f"MRR={sum(v['rr'] for v in hybrid.values()) / len(hybrid):.3f}\n")
        print(f"\nLogged to {test_log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
