import csv
import sqlite3

import pytest

import analyst
from analyst import Blocked, covers, run
from make_database import DB, build

if not DB.exists():
    build()


@pytest.mark.parametrize("sql", [
    "DROP TABLE orders", "DELETE FROM orders", "UPDATE products SET price = 1", "INSERT INTO products (product) VALUES ('x')",
    "CREATE TABLE x (a)", "SELECT 1; DROP TABLE orders", "PRAGMA writable_schema = 1", "ATTACH 'other.db' AS other",
    "VACUUM INTO 'copy.db'", "SELECT load_extension('x')", "SELECT randomblob(1000000000)", "BEGIN",
    "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT COUNT(*) FROM c",
    "SELECT COUNT(*) FROM order_items a, order_items b, order_items c", "", "-- nothing", "hello", "SELECT * FROM nowhere",
])
def test_blocked(sql):
    before = DB.read_bytes()
    with pytest.raises(Blocked):
        run(sql)
    assert DB.read_bytes() == before


def test_rows_are_limited():
    _, rows, cut = run("SELECT * FROM order_items")
    assert len(rows) == 200 and cut


def test_covers():
    assert covers([("a", 1), ("b", 2)], [("b",), ("a",)])          # extra column and other order
    assert covers([(1.004,)], [(1.0,)])
    assert not covers([("a",), ("b",)], [("a", 1), ("b", 2)])      # a column is missing
    assert not covers([("a", 2), ("b", 1)], [("a", 1), ("b", 2)])  # same values, wrong rows
    assert not covers([(1,)], [(1,), (1,)])


@pytest.mark.parametrize("question, sql, word", [
    ("Revenue in Penang in 2026?", "SELECT SUM(revenue) FROM sales WHERE year = '2026'", "Penang"),
    ("Revenue in 2026?", "SELECT SUM(revenue) FROM sales", "2026"),
    ("How many customers joined in 2026?", "SELECT COUNT(*) FROM customers WHERE joined_on > '2026-03-15'", "2026-03"),
    ("Average revenue per order?", "SELECT AVG(revenue) FROM sales", "AVG"),
    ("Who spent more than RM 400?", "SELECT customer FROM sales WHERE revenue > 400 GROUP BY customer", "HAVING"),
    ("How many orders were returned?", "SELECT COUNT(*) FROM sales WHERE status = 'returned'", "zero"),
    ("Profit for each category?", "SELECT category, profit FROM sales", "GROUP BY"),
    ("Which products were not sold on the website?", "SELECT DISTINCT product FROM sales WHERE channel = 'Website'", "NOT"),
])
def test_wrong_meaning_is_rejected(question, sql, word):
    result, reason = analyst.check(question, sql)
    assert result is None and word in reason


def fake_model(monkeypatch, *replies):
    replies = iter(replies)
    monkeypatch.setattr(analyst, "ask_model", lambda *_: next(replies))
    return analyst.answer("?")


def test_answer_needs_three_equal_results(monkeypatch):
    a = fake_model(monkeypatch, "SELECT 1", "SELECT 2", "SELECT 1", "SELECT 1", "SELECT 3")
    assert (a["status"], a["votes"], a["tries"], a["rows"]) == ("answer", 3, 4, [(1,)])
    a = fake_model(monkeypatch, "SELECT 1", "SELECT 2", "SELECT 1", "SELECT 2", "SELECT 3")
    assert (a["status"], a["votes"], a["tries"]) == ("not sure", 2, 5)


def test_rejected_query_gets_one_correction(monkeypatch):
    a = fake_model(monkeypatch, "SELECT oops", "SELECT 1", "SELECT 1", "DROP TABLE orders", "SELECT 1")
    assert (a["status"], a["votes"], a["tries"], len(a["queries"])) == ("answer", 3, 3, 5)
    assert fake_model(monkeypatch, *["SELECT oops"] * 10)["status"] == "not sure"


def test_no_data(monkeypatch):
    assert fake_model(monkeypatch, *["SELECT 'no data'"] * 3)["status"] == "no data"


def test_sales_view_against_a_separate_calculation():
    """Adds up the raw tables in Python and compares the total with the view."""
    db = sqlite3.connect(DB)
    done = {o for o, s in db.execute("SELECT order_id, status FROM orders") if s == "completed"}
    cost = dict(db.execute("SELECT product_id, cost FROM products"))
    items = [i for i in db.execute("SELECT order_id, product_id, quantity, unit_price FROM order_items") if i[0] in done]
    revenue, profit = db.execute("SELECT SUM(revenue), SUM(profit) FROM sales").fetchone()
    db.close()
    assert revenue == pytest.approx(sum(q * p for _, _, q, p in items), abs=0.01)
    assert profit == pytest.approx(sum(q * (p - cost[i]) for _, i, q, p in items), abs=0.01)


def test_my_own_sql_passes_all_checks():
    with open("questions.csv", encoding="utf-8") as f:
        questions = list(csv.DictReader(f))
    assert len(questions) == len({q["question"] for q in questions}) == 75
    for q in questions:
        result, reason = analyst.check(q["question"], q["sql"])
        assert result, f"{q['question']}: {reason}"
