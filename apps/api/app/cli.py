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
    sp = sub.add_parser("set-owner-password", help="Give the existing owner a new password (asked for, never passed as an argument) and sign out every session")
    sp.add_argument("--email", required=True)
    sub.add_parser("seed-demo", help="Development only: add the fictional demonstration cases")
    sub.add_parser("ensure-dev-owner", help="Development only: create the owner from OWNER_EMAIL/OWNER_PASSWORD if none exists")
    imp = sub.add_parser("import-suppressions", help="Import suppressions from a caw-export/1 JSON bundle (never weakens existing ones)")
    imp.add_argument("file")
    imp.add_argument("--workspace", help="Workspace id (default: the only workspace)")
    args = ap.parse_args(argv)
    try:
        with SessionLocal() as db:
            if args.cmd == "create-owner":
                pw = getpass.getpass("Password (min 12 chars): ")
                if not sys.stdin.isatty():
                    pw = pw.rstrip(chr(13))  # piped from a file written on Windows (CRLF)
                if sys.stdin.isatty() and getpass.getpass("Repeat the password: ") != pw:
                    raise DomainError("password_mismatch", "The two passwords differ; nothing was created.")
                bootstrap.create_owner_with_workspace(db, args.email, pw, args.name)
                print("Owner created.")
            elif args.cmd == "set-owner-password":
                from . import auth

                pw = getpass.getpass("New password (min 12 chars): ")
                if not sys.stdin.isatty():
                    pw = pw.rstrip(chr(13))
                if sys.stdin.isatty() and getpass.getpass("Repeat the new password: ") != pw:
                    raise DomainError("password_mismatch", "The two passwords differ; nothing was changed.")
                n = auth.set_owner_password(db, args.email, pw)
                db.commit()
                print(f"Password changed. {n} open session(s) signed out.")
            elif args.cmd == "seed-demo":
                print(json.dumps(bootstrap.seed_demo(db), indent=2))
            elif args.cmd == "import-suppressions":
                import uuid as _uuid

                from sqlalchemy import select

                from . import exports
                from .models import Workspace

                with open(args.file, encoding="utf-8") as fh:
                    doc = json.load(fh)
                if args.workspace:
                    ws = _uuid.UUID(args.workspace)
                else:
                    ids = db.scalars(select(Workspace.id)).all()
                    if len(ids) != 1:
                        raise DomainError("workspace_required", "Several workspaces exist; pass --workspace.")
                    ws = ids[0]
                print(json.dumps(exports.import_suppressions(db, ws, doc)))
                db.commit()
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
