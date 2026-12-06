"""The tuitype card (TuitypeCard.qml) only reads fields that `tuitype status --json` produces.

tuitype lives in its own repository (TUITYPE_REPO, default ~/src/tuitype); the test is skipped when it is not there.
The nested fields of a populated status are pinned by tuitype's own tests (tests/test_embedded.py, StatusShape)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

CARD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CARD.parents[1] / "common"))
import qml_contract  # noqa: E402

REPO = Path(os.environ.get("TUITYPE_REPO") or Path.home() / "src" / "tuitype")
# Nested fields of a status with a book and a session (see tuitype's StatusShape test).
NESTED = {"book": {"title", "author"}, "last_session": {"wpm", "accuracy", "keys", "ended_at"},
          "today": {"keys", "minutes"}}


@unittest.skipUnless((REPO / "src" / "tuitype" / "embedded.py").exists(), "tuitype is not checked out")
class Contract(unittest.TestCase):
    def test_qml_reads_only_fields_the_status_has(self):
        sys.path.insert(0, str(REPO / "src"))
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["TUITYPE_DB"] = os.path.join(tmp, "s.db")
            try:
                from tuitype import embedded, stats
                db = stats.connect()
                produced = embedded.status(db, signed_in=True)
                db.close()
            finally:
                os.environ.pop("TUITYPE_DB", None)
        available = set(produced).union(*NESTED.values())
        missing = qml_contract.qml_reads(CARD / "TuitypeCard.qml", [r"info", r"src\.value"]) - available
        self.assertEqual(missing, set())


if __name__ == "__main__":
    unittest.main()
