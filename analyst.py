"""Question in plain English -> SQL written by a local AI model -> checked by code -> run read-only by SQLite.

The AI only writes SQL. SQLite does every calculation, and the AI never sees or changes the numbers.
"""

import re
import sqlite3
import time
from collections import Counter
from itertools import permutations
from pathlib import Path

import requests

DB = Path(__file__).parent / "shop.db"
OLLAMA = "http://localhost:11434/api/chat"
MODEL = "qwen2.5-coder:1.5b"
TRIES = 5       # the AI writes the query up to this many times
AGREE = 3       # this many of them must give the same result
MAX_ROWS = 200
MAX_SECONDS = 2
FUNCTIONS = {"sum", "count", "avg", "min", "max", "total", "round", "abs", "strftime", "date", "julianday", "lower",
             "upper", "substr", "length", "trim", "like", "coalesce", "ifnull", "nullif", "cast", "row_number",
             "rank", "dense_rank", "lag", "lead", "instr", "replace"}

PROMPT = """You write one SQLite query that answers the question. Today is 2026-11-30.

sales: one row for each product in a completed order. Use it for every question about sales, revenue, profit or units.
  order_id, order_date ('2026-03-15'), year ('2026'), month ('2026-03'), channel ('Shop', 'Website', 'Shopee'),
  customer_id, customer, city, product, category, quantity, revenue, profit, status (always 'completed')
products: product_id, product, category, price, cost, stock, reorder_level
customers: customer_id, name, city, joined_on ('2026-03-15')
orders: order_id, order_date, customer_id, channel, year, month, status ('completed', 'cancelled', 'returned')

cities: 'Kuala Lumpur', 'Petaling Jaya', 'Shah Alam', 'Penang', 'Johor Bahru', 'Ipoh'
categories: 'Appliances', 'Cookware', 'Tableware', 'Storage'

Rules:
- Number of orders from sales: COUNT(DISTINCT order_id). Units sold: SUM(quantity).
- Average for each order: SUM(...) * 1.0 / COUNT(DISTINCT order_id), never AVG.
- Profit margin in percent: SUM(profit) * 100.0 / SUM(revenue).
- Customers who joined in a year: joined_on LIKE '2026%'.
- A product must be reordered when stock <= reorder_level.
- year and month are text: year = '2026', month = '2026-03'.
- Select only the columns that the question asks for.
- If these tables do not have the information, write: SELECT 'no data'
Answer with the SQL only."""

EXAMPLES = [
    ("What was the revenue from Tableware in 2025?",
     "SELECT SUM(revenue) FROM sales WHERE category = 'Tableware' AND year = '2025'"),
    ("Which 2 cities had the most orders?",
     "SELECT city, COUNT(DISTINCT order_id) AS orders FROM sales GROUP BY city ORDER BY orders DESC LIMIT 2"),
    ("How much rent do we pay?", "SELECT 'no data'"),
    ("Which products brought in more than RM 9000 in 2025?",
     "SELECT product FROM sales WHERE year = '2025' GROUP BY product HAVING SUM(revenue) > 9000"),
    ("What is the email address of Ravi Test?", "SELECT 'no data'"),
    ("How many products have a price above RM 100?", "SELECT COUNT(*) FROM products WHERE price > 100"),
]


class Blocked(Exception):
    """The query is not allowed or does not work."""


def _only_reading(action, name, detail, *_):
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and (detail or "").lower() in FUNCTIONS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def run(sql):
    """Runs one read-only query. Returns (column names, rows, True if rows were cut off)."""
    db = sqlite3.connect(f"{DB.as_uri()}?mode=ro", uri=True)
    try:
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 100_000)
        db.set_authorizer(_only_reading)
        stop = time.monotonic() + MAX_SECONDS
        db.set_progress_handler(lambda: time.monotonic() > stop, 10_000)
        cursor = db.execute(sql)
        if cursor.description is None:
            raise Blocked("This is not a question to the database.")
        rows = cursor.fetchmany(MAX_ROWS + 1)
        return [c[0] for c in cursor.description], rows[:MAX_ROWS], len(rows) > MAX_ROWS
    except (sqlite3.Error, sqlite3.Warning, ValueError) as error:
        text = str(error)
        if "not authorized" in text or "prohibited" in text:
            text = "Blocked: only reading is allowed."
        elif text == "interrupted":
            text = f"Stopped: the query took longer than {MAX_SECONDS} seconds."
        raise Blocked(text) from error
    finally:
        db.close()


def _cell(value):
    return round(float(value), 2) if isinstance(value, (int, float)) else value


def covers(wide, narrow):
    """True if `wide` holds the same rows as `narrow`, with or without extra columns. Order does not matter."""
    if len(wide) != len(narrow):
        return False
    if not narrow:
        return True
    if not len(narrow[0]) <= len(wide[0]) <= 8:
        return False
    target = Counter(tuple(map(_cell, r)) for r in narrow)
    columns = list(zip(*[tuple(map(_cell, r)) for r in wide]))
    return any(Counter(zip(*pick)) == target for pick in permutations(columns, len(narrow[0])))


MONTHS = "january february march april may june july august september october november december".split()
RELATIVE = re.compile(r"\b(this|last|previous|current|past|today|yesterday|quarter|half|ago|before)\b")
NAMES = ["Kuala Lumpur", "Petaling Jaya", "Shah Alam", "Penang", "Johor Bahru", "Ipoh", "Appliances", "Cookware",
         "Tableware", "Storage", "Shopee", "Website", "Rice cooker 1.8L", "Blender", "Electric kettle", "Air fryer",
         "Non-stick pan", "Wok 32cm", "Stock pot", "Knife set", "Dinner plates (6)", "Glass set (6)", "Coffee mug",
         "Cutlery set", "Storage box 20L", "Spice rack", "Lunch box", "Shoe rack"]


def problem(question, sql, rows):
    """Compares the query and its result with the question. Returns what is wrong, or None."""
    q, s = question.lower(), sql.lower()
    if rows == [("no data",)]:
        return None
    if "'no data'" in s:
        return "Use SELECT 'no data' alone, or not at all."
    # A name or a year in the question must be used, and dates that nobody asked for must not.
    for name in NAMES:
        short = re.sub(r" (\(6\)|1\.8l|32cm|20l)$", "", name.lower())
        if re.search(rf"\b{re.escape(short)}", q) and short not in s and not (short == "storage" and "storage box" in q):
            return f"The question is about {name}, but the query does not use '{name}'."
    years = set(re.findall(r"\b20\d\d\b", q))
    for year in years:
        if year not in s:
            return f"The question is about {year}, but the query does not filter on {year}."
    for year, month, day in re.findall(r"'(20\d\d)(?:-(\d\d))?(?:-(\d\d))?", s):
        if RELATIVE.search(q):
            break
        if year not in years:
            return f"The question does not mention {year}."
        if month and not any(re.search(rf"\b{m}\b", q) for m in MONTHS) and (month, day) not in {("01", "01"), ("12", "31")}:
            return f"The question does not mention the date {year}-{month}."
    if re.search(r"\b(not|never|without)\b", q) and not re.search(r"\bnot\b|\bexcept\b|<>|!=|= *0", s):
        return "The question asks what did NOT happen. Use NOT IN."
    # One row in sales is one product in one order, so these two are never what a person means.
    if "sales" in s and re.search(r"\bavg\s*\(\s*(distinct\s+)?(quantity|revenue|profit)\b", s):
        return "AVG in sales is per row. Use SUM(...) * 1.0 / COUNT(DISTINCT ...) instead."
    where = re.search(r"\bwhere\b(.*?)(\bgroup by\b|\border by\b|$)", s, re.S)
    if "sales" in s and where and re.search(r"\b(quantity|revenue|profit)\s*[<>]", where.group(1)):
        return "WHERE compares single rows. To compare totals, use GROUP BY and HAVING SUM(...)."
    # Results that look wrong
    if not rows or all(v is None or v == 0 for r in rows for v in r):
        return "The result is empty or zero. Check the table, the filters and the spelling of names."
    if len(rows) > 1 and isinstance(rows[0][0], str) and len({r[0] for r in rows}) < len(rows):
        return "The same name appears in several rows. Use GROUP BY and SUM(...)."
    return None


def ask_model(question, seed, temperature, rejected=None):
    messages = [{"role": "system", "content": PROMPT}]
    for q, sql in EXAMPLES:
        messages += [{"role": "user", "content": q}, {"role": "assistant", "content": sql}]
    messages.append({"role": "user", "content": question})
    if rejected:
        sql, reason = rejected
        messages += [{"role": "assistant", "content": sql},
                     {"role": "user", "content": f"That query is wrong. {reason} Question: {question} Write only the corrected SQL."}]
    reply = requests.post(OLLAMA, timeout=300, json={
        "model": MODEL, "stream": False, "messages": messages,
        "options": {"temperature": temperature, "seed": seed, "num_predict": 200, "num_ctx": 2048}})
    reply.raise_for_status()
    text = reply.json()["message"]["content"]
    fenced = re.search(r"```(?:sql)?\s*(.+?)```", text, re.S | re.I)
    return (fenced.group(1) if fenced else text).strip().rstrip(";").strip()


def check(question, sql):
    """Runs the query if it is allowed. Returns (result or None, reason for rejecting it or None)."""
    try:
        columns, rows, cut = run(sql)
    except Blocked as error:
        return None, str(error)
    reason = problem(question, sql, rows)
    return (None, reason) if reason else ({"sql": sql, "columns": columns, "rows": rows, "cut": cut}, None)


def answer(question):
    """Asks the AI several times. Only a result that AGREE accepted queries share is an answer."""
    queries, groups = [], []
    for seed in range(TRIES):
        temperature = 0 if seed == 0 else 0.7
        sql = ask_model(question, seed, temperature)
        result, reason = check(question, sql)
        queries.append({"sql": sql, "rejected": reason})
        if reason:  # one chance to correct it
            sql = ask_model(question, seed, 0.7, (sql, reason))
            result, reason = check(question, sql)
            queries.append({"sql": sql, "rejected": reason})
        if not result:
            continue
        for g in groups:
            if covers(g["rows"], result["rows"]) or covers(result["rows"], g["rows"]):
                g["votes"] += 1
                break
        else:
            groups.append({**result, "votes": 1})
        if max(g["votes"] for g in groups) >= AGREE:
            break
    best = max(groups, key=lambda g: g["votes"], default={"sql": "", "columns": [], "rows": [], "cut": False, "votes": 0})
    status = "not sure" if best["votes"] < AGREE else "no data" if best["rows"] == [("no data",)] else "answer"
    return {"question": question, "status": status, "tries": seed + 1, "queries": queries, **best}
