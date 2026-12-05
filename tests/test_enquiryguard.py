import concurrent.futures
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from enquiryguard import Queue, ReplayConflict, decide, evaluate

class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "queue.db"
        self.queue = Queue(self.path)
        self.cases = json.loads(Path("cases.json").read_text())

    def test_benchmark_has_distinct_cases_and_intended_tradeoffs(self):
        base = evaluate(self.cases, "baseline")["counts"]
        guard = evaluate(self.cases, "guarded", self.queue)["counts"]
        self.assertEqual(len({r["id"] for r in self.cases}), 30)
        self.assertEqual((base["unsupported_answers"], base["lost"]), (10, 10))
        self.assertEqual((guard["supported_citations"], guard["unsupported_answers"]), (10, 0))
        self.assertEqual((guard["retained_handoffs"], self.queue.count()), (20, 20))

    def test_concurrent_retries_create_one_durable_handoff(self):
        request = self.cases[-1]
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: decide(request, True, self.queue), range(12)))
        self.assertTrue(all(r.action == "handoff" for r in results))
        self.assertEqual(Queue(self.path).count(), 1)

    def test_replay_id_cannot_replace_query(self):
        self.queue.put("one", "original", "source_unavailable")
        with self.assertRaises(ReplayConflict):
            self.queue.put("one", "different", "source_unavailable")
        self.assertEqual(self.queue.count(), 1)

    def test_storage_failure_does_not_claim_saved_handoff(self):
        queue = Mock()
        queue.put.side_effect = OSError("disk unavailable")
        with self.assertRaises(OSError):
            decide(self.cases[-1], True, queue)

    def test_gate_is_deliberately_conservative_on_unseen_paraphrase(self):
        probe = {"id": "paraphrase", "query": "Can you give my homepage a face-lift?", "outage": False}
        self.assertEqual(decide(probe, True, self.queue).action, "handoff")

    def test_outage_handoff_is_not_an_answer_or_citation(self):
        result = decide(self.cases[-1], True, self.queue)
        self.assertEqual(result.reason, "source_unavailable")
        self.assertIsNone(result.answer)
        self.assertIsNone(result.source_id)

if __name__ == "__main__":
    unittest.main()
