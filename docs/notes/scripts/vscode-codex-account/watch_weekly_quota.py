"""Watch registered Windows VS Code accounts for a full seven-day Codex allowance."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
import json
import msvcrt
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import account
from quota_client import session
from quota_turn import send_once


PENDING = 10
REVIEW = 20
WEEK = 7 * 24 * 60 * 60
SUBMISSION_TOLERANCE = 5
RESET_JITTER = 2
REPEAT_AFTER = 30


def stamp():
    return int(time.time())


def local_time(value):
    return datetime.fromtimestamp(value).astimezone().isoformat(timespec="seconds") if value else "-"


def event_name(name):
    if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name)
            or re.fullmatch(r"con|prn|aux|nul|com[1-9]|lpt[1-9]", name, re.I)):
        raise argparse.ArgumentTypeError("Use a short event name containing letters, digits, - or _.")
    return name.lower()


@contextmanager
def exclusive(folder):
    with (folder / "watch.lock").open("a+b") as stream:
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def save(path, obj):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        draft = Path(f.name)
        try:
            f.write((json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
            f.close()
            for attempt in range(6):
                try:
                    os.replace(draft, path)
                    break
                except PermissionError:
                    if attempt == 5:
                        raise
                    time.sleep(0.05)
        finally:
            draft.unlink(missing_ok=True)


class Journal:
    def __init__(self, path, event, emails):
        self.path = path
        self.lock = threading.Lock()
        if path.exists():
            self.data = json.loads(path.read_bytes())
            if (self.data.get("version") != 1 or self.data.get("event") != event
                    or not isinstance(self.data.get("accounts"), dict) or not self.data["accounts"]):
                raise ValueError("Invalid event state; keep the journal for inspection.")
            if emails and set(emails) != set(self.data["accounts"]):
                raise ValueError("This event already belongs to a different set of accounts.")
            for entry in self.data["accounts"].values():
                if entry.get("phase") not in {"watching", "sending", "accepted", "sent"}:
                    raise ValueError("Unknown account state; keep the journal for inspection.")
        else:
            if not emails:
                raise ValueError("For a new event specify --account once per full registered email.")
            for email in emails:
                slot, expected = account.resolve_account(email)
                if expected.casefold() != email:
                    raise ValueError("Specify each account by full registered email.")
                account.check_login(slot)
            self.data = {"version": 1, "event": event, "createdAt": stamp(), "accounts": {
                email: {"phase": "watching", "checks": 0} for email in emails}}
            save(self.path, self.data)

    def read(self, email):
        with self.lock:
            return self.data["accounts"][email].copy()

    def update(self, email, **changes):
        with self.lock:
            accounts = self.data["accounts"].copy()
            accounts[email] = {**accounts[email], **changes}
            new = {**self.data, "accounts": accounts}
            save(self.path, new)
            self.data = new


def sample(quota):
    return {"at": stamp(), "usedPercent": quota["usedPercent"], "resetsAt": quota["resetsAt"]}


def reset_proof(entry, after):
    """Compare server timestamps. The API does not identify which request opened a window."""
    end = after["resetsAt"]
    if end is None:
        return {"status": "missing-reset"}
    start = end - WEEK
    if start > entry["sentAt"] + SUBMISSION_TOLERANCE and start <= entry["completedAt"]:
        return {"status": "during-turn"}
    if abs(start - entry["sentAt"]) > SUBMISSION_TOLERANCE:
        return {"status": "outside-submission"}

    # Each poll opens an independent app-server connection. Keep the earlier
    # sample across intervening polls until enough wall time has passed.
    first = entry.get("resetProof", {}).get("firstAfter")
    if first is None or abs(first["resetsAt"] - end) > RESET_JITTER:
        first = after

    # A full allowance can already show a provisional next reset. In that case,
    # compare with the recorded old cycle and describe what was visible before sending.
    baseline = None
    for key in ("beforeSend", "lastNonFull", "first"):
        prior = entry.get(key)
        if not prior or "resetsAt" not in prior:
            continue
        if key != "beforeSend" and prior["usedPercent"] == 0:
            continue
        old_end = prior["resetsAt"]
        if old_end is None:
            changed = key == "beforeSend"
        else:
            changed = min(abs(first["resetsAt"] - old_end), abs(end - old_end)) > RESET_JITTER
        if changed:
            baseline = key
            break
    if baseline is None:
        return {"status": "no-cycle-change"}

    status = "confirmed" if after["at"] - first["at"] >= REPEAT_AFTER else "awaiting-repeat"
    return {"status": status, "baseline": baseline, "firstAfter": first}


def has_readback(entry):
    # Older journals set resetAligned after a single approximate comparison.
    return entry.get("resetProof", {}).get("status") == "confirmed"


def result_code(entries):
    if any(e["phase"] == "watching" or (e["phase"] == "sent" and not has_readback(e)) for e in entries):
        return PENDING
    return REVIEW if any(e["phase"] != "sent" for e in entries) else 0


def poll(journal, email, open_session=session, submit=send_once):
    entry = journal.read(email)
    if entry["phase"] in ("sending", "accepted") or (entry["phase"] == "sent" and has_readback(entry)):
        return
    step = "read weekly quota"
    try:
        with open_session(email) as client:
            if entry["phase"] == "watching":
                observation = sample(client.weekly())
                recent = observation if observation["usedPercent"] else entry.get("last")
                non_full = {"lastNonFull": recent} if recent and recent["usedPercent"] else {}
                journal.update(email, first=entry.get("first", observation), last=observation,
                               checks=entry["checks"] + 1, error=None, **non_full)
                if observation["usedPercent"] != 0:
                    return

                def claim(thread_id, message_id, quota):
                    journal.update(email, phase="sending", threadId=thread_id, messageId=message_id,
                                   beforeSend=sample(quota), sentAt=stamp())

                def accepted(turn_id):
                    journal.update(email, phase="accepted", turnId=turn_id, acceptedAt=stamp())

                step = "submit and confirm the first message"
                confirmed = submit(client, claim, accepted)
                if confirmed is None:  # The second official reading no longer showed a full allowance.
                    last = sample(client.weekly())
                    journal.update(email, last=last, **({"lastNonFull": last} if last["usedPercent"] else {}))
                    return
                if not confirmed.get("replyReceived") or confirmed["turnId"] != journal.read(email).get("turnId"):
                    raise ValueError("Missing matching completion.")
                journal.update(email, phase="sent", completedAt=stamp(), error=None)
            step = "read reset time after message"
            entry = journal.read(email)
            after = sample(client.weekly())
            proof = reset_proof(entry, after)
            if after["resetsAt"] is not None:
                proof["inferredStart"] = after["resetsAt"] - WEEK
                proof["submissionDeltaSeconds"] = proof["inferredStart"] - entry["sentAt"]
            journal.update(email, afterSend=after, last=after, resetProof=proof, error=None)
    except Exception as exc:
        # Native responses and exception arguments can contain workspace or account data.
        # The persisted phase distinguishes a retryable read from a potentially delivered turn.
        journal.update(email, error={"at": stamp(), "step": step, "type": type(exc).__name__})


def show(data):
    print(f"Event {data['event']}", flush=True)
    for email, entry in data["accounts"].items():
        last = entry.get("last")
        print(f"  {email}  {entry['phase']}", end="")
        if last:
            print(f"  weekly remaining {100-last['usedPercent']}% at {local_time(last['at'])}"
                  f"  resets {local_time(last['resetsAt'])}", end="")
        print(flush=True)
        if "sentAt" in entry:
            print(f"    submitted {local_time(entry['sentAt'])}  "
                  f"reply confirmed {local_time(entry.get('completedAt'))}", flush=True)
        if entry["phase"] == "sent":
            proof = entry.get("resetProof", {})
            status = proof.get("status")
            descriptions = {
                "missing-reset": "the service has not supplied a reset time",
                "during-turn": "the inferred start falls later during this turn; exact submission timing is unconfirmed",
                "outside-submission": "the inferred start differs from submission by more than 5 seconds",
                "no-cycle-change": "the earlier readings do not establish a change of cycle",
                "awaiting-repeat": "waiting for a second matching reading",
                "confirmed": "two stable readings place the start within 5 seconds of submission",
            }
            print(f"    Weekly reset: {descriptions.get(status, 'awaiting verification')}", flush=True)
            if "inferredStart" in proof:
                print(f"    Inferred start {local_time(proof['inferredStart'])}  difference from submission "
                      f"{proof['submissionDeltaSeconds']:+d}s", flush=True)
            if status == "confirmed" and proof["baseline"] != "beforeSend":
                print("    The next reset was already visible before this message. "
                      "The earlier non-full reading showed a different cycle.", flush=True)
        if entry.get("error"):
            err = entry["error"]
            print(f"    {local_time(err['at'])}: {err['step']} ({err['type']})", flush=True)
        if entry["phase"] in ("sending", "accepted"):
            print("    Awaiting confirmation or manual review. A second message will not be submitted.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", required=True, type=event_name)
    parser.add_argument("--account", action="append", default=[], help="full email; repeat for each account")
    parser.add_argument("--interval", type=int, default=120, help="seconds between foreground polls (default 120)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--status", action="store_true", help="read the private local journal only")
    mode.add_argument("--prepare", action="store_true", help="register the account set without making requests")
    mode.add_argument("--once", action="store_true", help="one poll; exit 10 while pending, 20 if review is needed")
    args = parser.parse_args()
    try:
        if not (account.ROOT / "run.ps1").is_file():
            raise ValueError("Install the local vscodex account manager first.")
        if not 15 <= args.interval <= 86400:
            raise ValueError("Choose a foreground polling interval between 15 and 86400 seconds.")
        directory = account.ROOT / "quota-watch" / args.event
        path = directory / "state.json"
        if args.status:
            if not path.exists():
                raise ValueError("This event has no journal.")
            show(Journal(path, args.event, []).data)
            return 0
        directory.mkdir(parents=True, exist_ok=True)
        emails = [email.strip().casefold() for email in args.account]
        if len(set(emails)) != len(emails):
            raise ValueError("Each account may be specified only once.")
        if args.prepare and path.is_file():
            Journal(path, args.event, emails)
            return 0
        with exclusive(directory) as acquired:
            if not acquired:
                if args.once:
                    return PENDING
                raise ValueError("Another watcher already owns this event.")
            state = Journal(path, args.event, emails)
            if args.prepare:
                return 0
            while True:
                started = time.monotonic()
                with ThreadPoolExecutor(max_workers=min(4, len(state.data["accounts"]))) as pool:
                    list(pool.map(lambda email: poll(state, email), tuple(state.data["accounts"])))
                show(state.data)
                rc = result_code(state.data["accounts"].values())
                if args.once or rc != PENDING:
                    return rc
                time.sleep(max(1, args.interval - (time.monotonic()-started)))
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, KeyError) as exc:
        print(f"vscodex quota watcher: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
