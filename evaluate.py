"""Score four setups on 30 questions from the BIRD Mini-Dev benchmark.

Download BIRD Mini-Dev from https://bird-bench.github.io/ and unpack it, then:

    python evaluate.py path/to/MINIDEV

Needs ANTHROPIC_API_KEY. My run cost about $0.70 for these four setups.
"""
import csv
import json
import random
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import agents

DATABASES = ["california_schools", "student_club", "formula_1"]
SETUPS = {"one call": agents.single_call, "one call, vote of five": agents.single_call_vote,
          "three agents": agents.three_agents, "three agents, vote of five": agents.three_agents_vote}


def pick_questions(folder, n=30):
    """The same 30 questions every time: 9 simple, 15 moderate, 6 challenging."""
    items = [q for q in json.loads((folder / "mini_dev_sqlite.json").read_text()) if q["db_id"] in DATABASES]
    rng = random.Random(0)
    quota = {"simple": round(n * 0.3), "moderate": round(n * 0.5)}
    quota["challenging"] = n - sum(quota.values())
    chosen = []
    for level, count in quota.items():
        chosen += rng.sample([q for q in items if q["difficulty"] == level], count)
    return sorted(chosen, key=lambda q: q["question_id"])


def connect(folder, db):
    path = (folder / "dev_databases" / db / f"{db}.sqlite").resolve()
    return sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)


def correct(con, sql, gold):
    """Right means the same set of rows as the benchmark's answer."""
    _, rows, error = agents.run_sql(con, sql, timeout=60) if sql else (None, None, "no SQL")
    return error is None and set(rows) == gold


def main(folder):
    questions = pick_questions(folder)
    print(len(questions), "questions")
    table = []
    for name, setup in SETUPS.items():
        before = agents.cost()

        def answer(q):
            con = connect(folder, q["db_id"])
            try:
                gold = set(con.execute(q["SQL"]).fetchall())
                sql = setup(con, q["question"], agents.describe_schema(con), q["evidence"])
                return correct(con, sql, gold)
            except ValueError:            # the model never produced SQL
                return False
            finally:
                con.close()

        with ThreadPoolExecutor(10) as pool:
            right = sum(pool.map(answer, questions))
        table.append((name, right, len(questions), round(agents.cost() - before, 3)))
        print(f"{name:<28} {right}/{len(questions)}   ${table[-1][3]:.3f}")
    with open("my_scores.csv", "w", newline="") as f:
        csv.writer(f).writerows([("setup", "correct", "questions", "cost_usd"), *table])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
