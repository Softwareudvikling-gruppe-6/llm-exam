import os
import unittest

os.environ.setdefault("LLAMA_BASE_URL", "http://test.invalid/v1")
os.environ.setdefault("EMBED_BASE_URL", "http://test.invalid/v1")

import app.main as main
from app.store import Index, open_db, replace_all


class DirectorSearchTest(unittest.TestCase):
    def setUp(self):
        self.db = open_db(":memory:")
        row = {
            "title": "Festen",
            "year": "1998",
            "runtime": "101",
            "director": "Thomas Vinterberg",
            "writers": "",
            "actors": "Ulrich Thomsen as Christian",
            "genres": "dramafilm",
            "plot": "A family gathers.",
            "rating": "8",
            "votes": "1",
        }
        chunks = main.film_chunks(row)
        replace_all(
            self.db,
            [(text, [1.0, 0.0] if "directed by" not in text else [0.95, 0.05]) for text in chunks],
        )
        main.index = Index(self.db)

        class FakeEmb:
            def embed_query(self, _text: str):
                return [1.0, 0.0]

        main.embeddings = FakeEmb()

    def test_who_directed_promotes_director_line(self):
        found = main.search("Who directed Festen?", self.db)
        self.assertTrue(found)
        self.assertIn("directed by", found[0]["text"])

    def tearDown(self):
        main.index = None
        self.db.close()


if __name__ == "__main__":
    unittest.main()