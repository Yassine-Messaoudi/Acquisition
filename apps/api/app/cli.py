"""Operator commands: python -m app.cli <command>."""
from __future__ import annotations

import argparse
import getpass
import json
import sys

from .db import SessionLocal
from .shared import DomainError


def main(argv: list[str] | None = None) -> int:
    from . import bootstrap

    ap = argparse.ArgumentParser(prog="app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    co = sub.add_parser("create-owner", help="Create the single owner account and workspace defaults")
    co.add_argument("--email", required=True)
    co.add_argument("--name", default="Owner")
    sub.add_parser("seed-demo", help="Development only: add the fictional demonstration cases")
    sub.add_parser("ensure-dev-owner", help="Development only: create the owner from OWNER_EMAIL/OWNER_PASSWORD if none exists")
    args = ap.parse_args(argv)
    try:
        with SessionLocal() as db:
            if args.cmd == "create-owner":
                pw = getpass.getpass("Password (min 12 chars): ")
                bootstrap.create_owner_with_workspace(db, args.email, pw, args.name)
                print("Owner created.")
            elif args.cmd == "seed-demo":
                print(json.dumps(bootstrap.seed_demo(db), indent=2))
            elif args.cmd == "ensure-dev-owner":
                bootstrap.ensure_dev_owner(db)
                db.commit()
                print("ok")
    except DomainError as e:
        print(f"error: {e.message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
