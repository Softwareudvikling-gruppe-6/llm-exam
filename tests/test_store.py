import unittest

from app.store import cosine, nearest, open_db, replace_all


class StoreTest(unittest.TestCase):
    def test_identical_vectors_score_one(self):
        self.assertEqual(cosine([1.0, 0.0], [1.0, 0.0]), 1.0)

    def test_nearest_returns_the_closest_text(self):
        db = open_db(":memory:")
        replace_all(db, [("Festen", [1.0, 0.0]), ("Pelle", [0.0, 1.0])])
        self.assertEqual(nearest(db, [0.9, 0.1], k=1), ["Festen"])


if __name__ == "__main__":
    unittest.main()
