"""Evaluation harness.

  python -m eval.run            dev postings (the ones you tune on, so these numbers are optimistic)
  python -m eval.run --final    the test posting: logged, and refused if it was already evaluated
"""
import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from app.services.scoring import DEFAULT_WEIGHTS
from eval.components import compute
from eval.config import AS_OF
from eval.dataset import evaluation_readiness_reasons, load, validate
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
    for drop in DEFAULT_WEIGHTS:
        w = {k: (0.0 if k == drop else v) for k, v in DEFAULT_WEIGHTS.items()}
        out[f"hybrid_without_{drop}"] = lambda c, w=w: combine(c, w)
    return out


def git_commit():
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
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
    args = ap.parse_args()

    ds = load()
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

    if args.final and TEST_LOG.exists() and TEST_LOG.read_text(encoding="utf-8").strip() and not args.again:
        print("The test posting was already evaluated (eval/results/test_runs.log).")
        print("A repeat counts as tuning on the test set. Use --again only if you will report it.")
        return 1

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
        f"split={split}  evaluation_status={evaluation_status}  "
        f"commit={git_commit()}  as_of={AS_OF}  weights={DEFAULT_WEIGHTS}"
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

    output_path = args.output or RESULTS / f"{split}_latest.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "split": split, "commit": git_commit(), "as_of": str(AS_OF), "weights": DEFAULT_WEIGHTS,
        "evaluation_status": evaluation_status,
        "readiness_reasons": readiness_reasons,
        "postings": {pid: {"title": ds.postings[pid]["title"], "n_relevant": len(ds.relevant(pid))} for pid in pids},
        "results": results,
        "top_k": top_k,
    }
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nWrote {output_path}")
    if args.final:
        hybrid = results["hybrid"]
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with open(TEST_LOG, "a", encoding="utf-8") as fh:
            fh.write(f"{stamp}\t{git_commit()}\t{json.dumps(DEFAULT_WEIGHTS)}\t"
                    f"hybrid P@5={sum(v['p@5'] for v in hybrid.values()) / len(hybrid):.3f} "
                    f"MRR={sum(v['rr'] for v in hybrid.values()) / len(hybrid):.3f}\n")
        print("\nLogged to eval/results/test_runs.log")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())