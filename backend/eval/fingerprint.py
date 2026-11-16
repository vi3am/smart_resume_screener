"""Shared fingerprint for the exact dataset and review inputs used by evaluation."""
import hashlib
from pathlib import Path


def dataset_fingerprint(
    data_dir: Path,
    review_file: str,
    review_status_file: str,
) -> str:
    """Hash fixed dataset inputs plus the selected review and attestation files."""
    data_dir = Path(data_dir)
    paths = [
        data_dir / name
        for name in (
            "manifest.json",
            "postings.json",
            "split.json",
            "PROVENANCE.md",
            "RUBRIC.md",
            review_file,
            review_status_file,
        )
    ]
    paths.extend(sorted((data_dir / "cvs").glob("*.txt")))

    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda item: item.relative_to(data_dir).as_posix()):
        if not path.is_file():
            continue
        digest.update(path.relative_to(data_dir).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()
