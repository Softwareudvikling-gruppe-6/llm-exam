import json
import math
import sqlite3

import numpy as np


def cosine(left, right):
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


def open_db(path):
    db = sqlite3.connect(path, check_same_thread=False)
    db.execute("create table if not exists chunks (text text, embedding text)")
    return db


def replace_all(db, rows):
    db.execute("delete from chunks")
    db.executemany(
        "insert into chunks (text, embedding) values (?, ?)",
        [(text, json.dumps(vector)) for text, vector in rows],
    )
    db.commit()


def replace_all_raw(db, rows):
    """Like replace_all, but the embeddings are already JSON strings."""
    db.execute("delete from chunks")
    db.executemany("insert into chunks (text, embedding) values (?, ?)", rows)
    db.commit()


class Index:
    """All stored chunks with their vectors in one matrix, so a search is one matrix product."""

    def __init__(self, db):
        self.texts = []
        vectors = []
        for text, raw in db.execute("select text, embedding from chunks"):
            self.texts.append(text)
            vectors.append(np.array(json.loads(raw), dtype=np.float64))
        self.vectors = np.vstack(vectors) if vectors else np.zeros((0, 0))
        self.norms = np.linalg.norm(self.vectors, axis=1) if vectors else np.zeros(0)

    def nearest(self, vector, min_score, among=None):
        """The ten best chunks at or above the score. With among, only the chunks at those positions count."""
        if not self.texts:
            return []
        query = np.asarray(vector, dtype=np.float64)
        query_norm = np.linalg.norm(query)
        denominator = self.norms * query_norm
        scores = np.where(denominator == 0, 0.0, self.vectors @ query / np.where(denominator == 0, 1.0, denominator))
        keep = np.flatnonzero(scores >= min_score)
        if among is not None:
            keep = np.intersect1d(keep, among)
        keep = keep[np.argsort(-scores[keep], kind="stable")][:10]
        return [{"score": float(scores[i]), "text": self.texts[i]} for i in keep]


def nearest(db, vector, min_score):
    return Index(db).nearest(vector, min_score)
