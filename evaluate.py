"""Asks every question in questions.csv and compares the result with the result of my own SQL.

  python evaluate.py practice   questions I used while writing the prompt
  python evaluate.py test       questions I kept for the end
"""

import csv
import json
import sys
import time

from analyst import AGREE, MODEL, TRIES, Blocked, answer, covers, run


def is_right(rows, gold_sql):
    return covers(rows, run(gold_sql)[1])


def main(part):
    with open("questions.csv", encoding="utf-8") as f:
        questions = [q for q in csv.DictReader(f) if q["set"] == part]
    done = []
    for q in questions:
        started = time.perf_counter()
        a = answer(q["question"])
        try:
            first_right = is_right(run(a["queries"][0]["sql"])[1], q["sql"])
        except Blocked:
            first_right = False
        done.append({**a, "gold_sql": q["sql"], "seconds": round(time.perf_counter() - started, 1),
                     "first_try_right": first_right, "right": a["status"] != "not sure" and is_right(a["rows"], q["sql"])})
        mark = "not sure" if a["status"] == "not sure" else "right" if done[-1]["right"] else "WRONG"
        print(f"{mark:9}{a['votes']}/{a['tries']}  first try {'right' if first_right else 'WRONG'}  {q['question']}\n          {a['sql']}", flush=True)
    answered = [d for d in done if d["status"] != "not sure"]
    summary = {"model": MODEL, "tries": TRIES, "agree": AGREE, "questions": len(done),
               "first_try_right": sum(d["first_try_right"] for d in done), "answered": len(answered),
               "answered_right": sum(d["right"] for d in answered), "not_sure": len(done) - len(answered),
               "seconds_per_question": round(sum(d["seconds"] for d in done) / len(done), 1)}
    print(summary)
    with open(f"results_{part}.json", "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "questions": done}, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "test")
