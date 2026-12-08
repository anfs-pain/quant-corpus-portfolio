from pathlib import Path
import unittest
from chunker import chunk_markdown, atomic_units
from demo import retrieve

FIXTURES = Path(__file__).with_name("fixtures")

class CorpusTests(unittest.TestCase):
    def test_retrieval_has_provenance(self):
        rows = retrieve("chronological holdout", FIXTURES)
        self.assertEqual(rows[0]["document"], "experiment-notes.md")
        self.assertEqual(rows[0]["section"], "Temporal validation")

    def test_order_and_math(self):
        chunks = chunk_markdown((FIXTURES/"experiment-notes.md").read_text())
        self.assertEqual([c.index for c in chunks], list(range(len(chunks))))
        self.assertIn("$$\nx = 1\n$$", atomic_units("Prose.\n\n$$\nx = 1\n$$\n\nText"))
        self.assertTrue(any(c.text.count("$$") == 2 for c in chunks))

    def test_no_result(self):
        self.assertEqual(retrieve("quokka",FIXTURES),[])
