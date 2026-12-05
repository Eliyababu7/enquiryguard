"""Offline synthetic benchmark for a FAQ assistant's abstention and handoff."""
import argparse
import json
import re
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path

@dataclass(frozen=True)
class Source:
    id: str
    keywords: frozenset
    answer: str

SOURCES = (
    Source("FAQ-01", frozenset("redesign refresh rebuild existing website site".split()),
           "An existing website can be reviewed before a redesign quote is prepared."),
    Source("FAQ-02", frozenset("payment invoice deposit stripe billing".split()),
           "A deposit is required only after you accept a written proposal."),
    Source("FAQ-03", frozenset("booking schedule appointment calendar".split()),
           "You can request a discovery appointment; the team confirms availability."),
    Source("FAQ-04", frozenset("support maintenance updates support-plan".split()),
           "Maintenance can be arranged separately after handover."),
    Source("FAQ-05", frozenset("prototype automation assistant chatbot ai".split()),
           "AI enquiries start with a review of the workflow and its failure cases."),
)
BY_ID = {s.id: s for s in SOURCES}
# Illustrative keyword gate, not a calibrated probability and not a deployed LLM.
MIN_MATCH, MIN_MARGIN = 2, 1
UNKNOWN = frozenset("refund guaranteed guarantee legal discount free weekend sunday tomorrow price cost".split())

@dataclass(frozen=True)
class Result:
    action: str
    source_id: str | None = None
    answer: str | None = None
    reason: str | None = None

class ReplayConflict(ValueError):
    """The same logical request ID cannot be silently reused with new contents."""

class Queue:
    def __init__(self, path):
        self.path = path
        with self.txn() as db:
            db.execute("CREATE TABLE IF NOT EXISTS handoff (id TEXT PRIMARY KEY, query TEXT NOT NULL, reason TEXT NOT NULL)")

    def txn(self):
        from contextlib import contextmanager
        @contextmanager
        def manage():
            with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
                yield db
        return manage()

    def put(self, event, query, reason):
        with self.txn() as db:
            db.execute("INSERT OR IGNORE INTO handoff VALUES (?, ?, ?)", (event, query, reason))
            old = db.execute("SELECT query FROM handoff WHERE id = ?", (event,)).fetchone()
            if old != (query,):
                raise ReplayConflict("Event ID already identifies a different query")

    def count(self):
        with self.txn() as db:
            return db.execute("SELECT COUNT(*) FROM handoff").fetchone()[0]

def rank(query):
    tokens = set(re.findall(r"[a-z]+(?:-[a-z]+)*", query.lower()))
    scores = sorted(((len(tokens & s.keywords), s.id) for s in SOURCES),
                    key=lambda row: (-row[0], row[1]))
    return tokens, scores

def decide(case, guarded, queue=None):
    query = case["query"]
    if case["outage"]:
        if not guarded:
            return Result("lost", reason="source_unavailable")
        result = Result("handoff", reason="source_unavailable")
    else:
        tokens, scores = rank(query)
        (best, top), (second, _) = scores[:2]
        if guarded and (best < MIN_MATCH or best - second < MIN_MARGIN or tokens & UNKNOWN):
            result = Result("handoff", reason="insufficient_or_ambiguous_evidence")
        else:
            return Result("answer", source_id=top if guarded else None, answer=BY_ID[top].answer)
    if queue is None:
        raise ValueError("A handoff must be persisted before acknowledging it")
    queue.put(case["id"], query, result.reason)
    return result

def evaluate(cases, mode, queue=None):
    counters = dict(cases=len(cases), correct_answers=0, unsupported_answers=0,
                    supported_citations=0, missed_answerable=0, retained_handoffs=0, lost=0)
    rows = []
    for case in cases:
        result = decide(case, mode == "guarded", queue)
        correct = result.action == "answer" and case["expected"] in BY_ID and result.answer == BY_ID[case["expected"]].answer
        if result.action == "answer":
            counters["correct_answers" if correct else "unsupported_answers"] += 1
            if correct and result.source_id == case["expected"]:
                counters["supported_citations"] += 1
        if result.action != "answer" and case["expected"] in BY_ID:
            counters["missed_answerable"] += 1
        if result.action == "handoff" and case["expected"] == "handoff":
            counters["retained_handoffs"] += 1
        if result.action == "lost":
            counters["lost"] += 1
        rows.append({"id": case["id"], "kind": case["kind"], "query": case["query"],
                     "expected": case["expected"], **asdict(result)})
    return {"counts": counters, "rows": rows}

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cases", type=Path, default=Path(__file__).with_name("cases.json"))
    cli.add_argument("--report", type=Path, help="Write auditable per-case JSON")
    args = cli.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    ids = [c["id"] for c in cases]
    if len(set(ids)) != len(ids) or not cases:
        cli.error("Cases must have unique IDs and there must be at least one case")
    with tempfile.TemporaryDirectory() as temp:
        queue = Queue(Path(temp) / "handoff.sqlite3")
        result = {"baseline": evaluate(cases, "baseline"), "guarded": evaluate(cases, "guarded", queue)}
        result["guarded"]["queue_rows"] = queue.count()
    if args.report:
        args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{'Metric':27} {'Baseline':>8} {'Guarded':>8}")
    for key, value in result["baseline"]["counts"].items():
        print(f"{key:27} {value:8} {result['guarded']['counts'][key]:8}")

if __name__ == "__main__":
    main()
