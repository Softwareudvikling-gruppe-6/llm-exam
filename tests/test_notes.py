import unittest

from app.main import notes_for


class NotesForTest(unittest.TestCase):
    def test_a_question_about_an_absent_film_keeps_no_notes(self):
        hits = [
            {"score": 0.9, "text": "Festen (1998). directed by Thomas Vinterberg."},
            {"score": 0.8, "text": "Idioterne (1998). directed by Lars von Trier."},
        ]
        self.assertEqual(notes_for("Who directed Jagten?", hits), [])

    def test_keeps_only_the_film_named_in_the_question(self):
        named = {"score": 0.7, "text": "Olsen-banden (1968). directed by Erik Balling."}
        other = {"score": 0.95, "text": "Festen (1998). directed by Thomas Vinterberg."}
        self.assertEqual(notes_for("Who directed Olsen-banden?", [other, named]), [named])

    def test_a_shorter_title_does_not_claim_a_longer_title(self):
        short = {"score": 0.9, "text": "Festen (1998). directed by Thomas Vinterberg."}
        long = {"score": 0.8, "text": "Klassefesten (2011). directed by Niels."}
        self.assertEqual(notes_for("Who directed Klassefesten?", [short, long]), [long])
        self.assertEqual(notes_for("Who directed Festen?", [short, long]), [short])
