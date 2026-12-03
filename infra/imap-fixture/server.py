"""Local, read-only IMAP fixture for development (Python standard library only).

Serves the messages captured by Mailpit that are addressed to the logged-in user, so the workspace's real IMAP
synchronization (EXAMINE, UID SEARCH, UID FETCH BODY.PEEK[]) runs end to end without any external mailbox.

* Any username is accepted; the password must equal IMAP_FIXTURE_PASSWORD when that is set.
* UIDs are assigned in arrival order and are stable while the process runs. UIDVALIDITY is the process start time,
  so restarting the fixture changes it and exercises the client's rescan path.
* The mailbox is read-only: STORE, COPY, EXPUNGE, APPEND and SELECT-for-write are refused.
* Plain TCP without TLS: bind to the compose network only. Never expose this port publicly.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
import urllib.request

MAILPIT = os.environ.get("MAILPIT_API", "http://mailpit:8025").rstrip("/")
PASSWORD = os.environ.get("IMAP_FIXTURE_PASSWORD", "")
PORT = int(os.environ.get("IMAP_FIXTURE_PORT", "1143"))
UIDVALIDITY = int(time.time())
MAX_LITERAL = 64 * 1024

log = logging.getLogger("imap-fixture")
_uids: dict[str, int] = {}  # Mailpit message ID -> UID (one global sequence: UIDs stay unique per mailbox)
_next_uid = 1


def _get(path: str) -> bytes:
    with urllib.request.urlopen(f"{MAILPIT}{path}", timeout=10) as r:  # noqa: S310 - fixed local service URL
        return r.read()


def _messages_for(user: str) -> list[tuple[int, str]]:
    """(uid, mailpit id) for messages whose To/Cc contains the user, oldest first."""
    global _next_uid
    data = json.loads(_get("/api/v1/messages?limit=1000"))
    msgs = sorted(data.get("messages") or [], key=lambda m: m.get("Created") or "")
    out = []
    for m in msgs:
        mid = m["ID"]
        if mid not in _uids:
            _uids[mid] = _next_uid
            _next_uid += 1
        rcpts = [(a.get("Address") or "").lower() for a in (m.get("To") or []) + (m.get("Cc") or [])]
        rcpts += [(a.get("Address") or "").lower() for a in (m.get("Bcc") or [])]
        if user.lower() in rcpts:
            out.append((_uids[mid], mid))
    return out


def _parse_set(spec: str, max_uid: int) -> set[int] | tuple[int, int]:
    """UID set such as '5', '3:7', '4:*', '1,3,5:6'. '*' is the highest UID in the mailbox."""
    out: set[int] = set()
    for part in spec.split(","):
        if ":" in part:
            a, b = part.split(":", 1)
            lo = max_uid if a == "*" else int(a)
            hi = max_uid if b == "*" else int(b)
            lo, hi = min(lo, hi), max(lo, hi)
            out.update(range(lo, hi + 1))
        else:
            out.add(max_uid if part == "*" else int(part))
    return out


class Session:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self.r, self.w = reader, writer
        self.user: str | None = None
        self.selected = False
        self.view: list[tuple[int, str]] = []

    def send(self, line: str | bytes) -> None:
        self.w.write(line if isinstance(line, bytes) else line.encode() + b"\r\n")

    async def run(self) -> None:
        self.send("* OK [CAPABILITY IMAP4rev1 UIDPLUS] read-only development IMAP fixture ready")
        await self.w.drain()
        while True:
            raw = await self.r.readline()
            if not raw:
                return
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            m = re.match(r"(\S+)\s+(\S+)\s*(.*)$", line)
            if not m:
                self.send("* BAD malformed command")
                continue
            tag, cmd, args = m.group(1), m.group(2).upper(), m.group(3)
            if re.search(r"\{\d+\}$", args):  # literals are not needed by the client; refuse them
                self.send(f"{tag} BAD literals are not supported by this fixture")
                await self.w.drain()
                continue
            try:
                done = await self.dispatch(tag, cmd, args)
            except Exception as e:  # noqa: BLE001 - report and keep the connection usable
                log.exception("command failed")
                self.send(f"{tag} NO {type(e).__name__}")
                done = False
            await self.w.drain()
            if done:
                return

    async def dispatch(self, tag: str, cmd: str, args: str) -> bool:
        if cmd == "CAPABILITY":
            self.send("* CAPABILITY IMAP4rev1 UIDPLUS")
            self.send(f"{tag} OK CAPABILITY completed")
        elif cmd == "NOOP":
            self.send(f"{tag} OK NOOP completed")
        elif cmd == "LOGOUT":
            self.send("* BYE logging out")
            self.send(f"{tag} OK LOGOUT completed")
            return True
        elif cmd == "LOGIN":
            parts = re.findall(r'"((?:[^"\\]|\\.)*)"|(\S+)', args)
            vals = [a or b for a, b in parts]
            if len(vals) != 2:
                self.send(f"{tag} BAD LOGIN needs user and password")
            elif PASSWORD and vals[1] != PASSWORD:
                self.send(f"{tag} NO [AUTHENTICATIONFAILED] invalid credentials")
            else:
                self.user = vals[0]
                self.send(f"{tag} OK LOGIN completed")
        elif self.user is None:
            self.send(f"{tag} NO log in first")
        elif cmd in ("SELECT", "EXAMINE"):
            name = args.strip().strip('"')
            if name.upper() != "INBOX":
                self.send(f"{tag} NO [NONEXISTENT] only INBOX exists")
                return False
            self.view = await asyncio.to_thread(_messages_for, self.user)
            self.selected = True
            self.send("* FLAGS (\\Seen)")
            self.send(f"* {len(self.view)} EXISTS")
            self.send("* 0 RECENT")
            self.send(f"* OK [UIDVALIDITY {UIDVALIDITY}] UIDs valid")
            self.send(f"* OK [UIDNEXT {(self.view[-1][0] + 1) if self.view else 1}] predicted next UID")
            self.send("* OK [PERMANENTFLAGS ()] read-only")
            self.send(f"{tag} OK [READ-ONLY] {cmd} completed")
        elif cmd == "LIST":
            self.send('* LIST () "/" INBOX')
            self.send(f"{tag} OK LIST completed")
        elif cmd == "UID" and self.selected:
            sub, _, rest = args.partition(" ")
            sub = sub.upper()
            max_uid = self.view[-1][0] if self.view else 0
            if sub == "SEARCH":
                m = re.search(r"UID\s+(\S+)", rest, re.IGNORECASE)
                wanted = _parse_set(m.group(1), max_uid) if m else {u for u, _ in self.view}
                hits = [str(u) for u, _ in self.view if u in wanted]
                self.send("* SEARCH" + ("" if not hits else " " + " ".join(hits)))
                self.send(f"{tag} OK SEARCH completed")
            elif sub == "FETCH":
                spec, _, items = rest.partition(" ")
                wanted = _parse_set(spec, max_uid)
                for seq, (uid, mid) in enumerate(self.view, start=1):
                    if uid not in wanted:
                        continue
                    if "BODY" in items.upper():
                        body = await asyncio.to_thread(_get, f"/api/v1/message/{mid}/raw")
                        self.send(f"* {seq} FETCH (UID {uid} BODY[] {{{len(body)}}}".encode() + b"\r\n" + body + b")\r\n")
                    else:
                        self.send(f"* {seq} FETCH (UID {uid} FLAGS ())")
                self.send(f"{tag} OK FETCH completed")
            else:
                self.send(f"{tag} NO UID {sub} is not available in a read-only fixture")
        elif cmd in ("CLOSE", "UNSELECT"):
            self.selected = False
            self.send(f"{tag} OK {cmd} completed")
        else:
            self.send(f"{tag} NO {cmd} is not available in a read-only fixture")
        return False


async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        await Session(reader, writer).run()
    except (ConnectionError, asyncio.IncompleteReadError):
        pass
    finally:
        writer.close()


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    server = await asyncio.start_server(handle, host="0.0.0.0", port=PORT)  # noqa: S104 - compose network only
    log.info("IMAP fixture on port %s, UIDVALIDITY %s, reading %s", PORT, UIDVALIDITY, MAILPIT)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
