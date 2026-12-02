import json
import math
import sqlite3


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


def nearest(db, vector, min_score):
    scored = [
        {"score": cosine(vector, json.loads(raw)), "text": text}
        for text, raw in db.execute("select text, embedding from chunks")
    ]
    scored = [item for item in scored if item["score"] >= min_score]
    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[:10]
