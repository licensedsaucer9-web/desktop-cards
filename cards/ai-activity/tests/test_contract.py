"""The AI activity card (AiActivityCard.qml) only reads fields that `ai-activity --json` produces."""
import sys
import unittest
from pathlib import Path

CARD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CARD.parents[1] / "common"))

import qml_contract  # noqa: E402

# A made-up sample in the producer's shape; this repository is public, so no real agent appears here.
SAMPLE = {
    "generated_at": 1700000000.0,
    "errors": {},
    "agents": [
        {"platform": "example", "key": "one", "state": "working", "name": "Example", "model": "example-1", "agent": None,
         "parent": None, "repo": "example-repo", "worktree": None, "cwd": "~/example", "task": "Write the thing",
         "elapsed": 720, "duration_kind": "turn", "duration_label": "for", "age": 4, "note": None,
         "evidence": {"state": "observed", "model": "observed", "repo": "observed", "task": "inferred"}},
        {"platform": "example", "key": "two", "state": "finished", "name": "Example", "model": None, "agent": "helper",
         "parent": "one", "repo": None, "worktree": None, "cwd": "~/example", "task": "Check the thing",
         "elapsed": 180, "duration_kind": "session", "duration_label": "elapsed", "age": 180, "note": None,
         "evidence": {"state": "observed", "model": "unknown", "repo": "unknown", "task": "inferred"}},
    ],
}


class Contract(unittest.TestCase):
    def test_qml_reads_only_fields_the_json_has(self):
        missing = qml_contract.qml_reads(CARD / "AiActivityCard.qml",
                                         [r"modelData", r"src\.value", r"agent"]) \
            - qml_contract.json_keys(SAMPLE)
        self.assertEqual(missing, set())


if __name__ == "__main__":
    unittest.main()
