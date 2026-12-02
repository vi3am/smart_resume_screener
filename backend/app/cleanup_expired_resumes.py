from app.database import SessionLocal
from app.services.resume_uploads import UPLOAD_DIR
from app.services.resume_retention import run_retention_sweep


def main() -> None:
    db = SessionLocal()
    try:
        counts = run_retention_sweep(db, UPLOAD_DIR)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    print(
        f"Deleted {counts['resumes']} expired resume records, {counts['batches']} "
        f"expired upload batches, {counts['refresh_tokens']} expired refresh tokens, "
        f"{counts['otp_challenges']} expired OTP challenges, and {counts['files']} stale upload files."
    )


if __name__ == "__main__":
    main()
