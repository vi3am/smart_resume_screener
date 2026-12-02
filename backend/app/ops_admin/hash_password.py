"""CLI helper to generate a bcrypt password hash for OPS_ADMIN_PASSWORD_HASH.
python -m app.ops_admin.hash_password"""
import argparse
import getpass
import sys

from passlib.context import CryptContext

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def _hash_ops_password(password: str) -> str:
    return _pwd_context.hash(password)


def _validate_ops_password(password: str) -> str:
    encoded_len = len(password.encode("utf-8"))
    if encoded_len < 12:
        raise ValueError("Ops admin password must be at least 12 UTF-8 bytes")
    if encoded_len > 72:
        raise ValueError("Ops admin password must be at most 72 UTF-8 bytes")
    return password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.ops_admin.hash_password",
        description="Generate a bcrypt hash for OPS_ADMIN_PASSWORD_HASH.",
    )
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="Read the password from standard input instead of interactive prompt.",
    )
    args = parser.parse_args(argv)

    if args.stdin:
        password = sys.stdin.read().rstrip("\r\n")
    else:
        password = getpass.getpass("Ops admin password (12-72 bytes): ")
        confirm = getpass.getpass("Confirm ops admin password: ")
        if password != confirm:
            print("Passwords do not match.", file=sys.stderr)
            return 1

    try:
        _validate_ops_password(password)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(_hash_ops_password(password))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
