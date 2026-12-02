import unittest

from app.store import cosine, nearest, open_db, replace_all


class StoreTest(unittest.TestCase):
    def test_identical_vectors_score_one(self):
        self.assertEqual(cosine([1.0, 0.0], [1.0, 0.0]), 1.0)

    def test_nearest_returns_scores_at_or_above_the_minimum(self):
        db = open_db(":memory:")
        replace_all(db, [("Festen", [1.0, 0.0]), ("Pelle", [0.0, 1.0])])
        found = nearest(db, [0.9, 0.1], min_score=0.7)
        self.assertEqual([item["text"] for item in found], ["Festen"])
        self.assertGreaterEqual(found[0]["score"], 0.7)

    def test_nearest_returns_at_most_ten(self):
        db = open_db(":memory:")
        replace_all(db, [(str(i), [1.0, 0.0]) for i in range(12)])
        found = nearest(db, [1.0, 0.0], min_score=0.7)
        self.assertEqual(len(found), 10)


if __name__ == "__main__":
    unittest.main()
