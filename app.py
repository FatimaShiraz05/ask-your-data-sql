import json
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

from analyst import AGREE, MODEL, Blocked, answer, run
from make_database import DB, build

HERE = Path(__file__).parent
if not DB.exists():
    build()
TEST = json.loads((HERE / "results_test.json").read_text(encoding="utf-8"))
PRACTICE = json.loads((HERE / "results_practice.json").read_text(encoding="utf-8"))
S = TEST["summary"]


@st.cache_data(ttl=60)
def model_is_here():
    try:
        tags = requests.get("http://localhost:11434/api/tags", timeout=1).json()
        return any(m["name"] == MODEL for m in tags["models"])
    except (requests.RequestException, ValueError, KeyError):
        return False


def show(columns, rows, cut=False):
    table = pd.DataFrame(rows, columns=[f"{c} ({i})" if c in columns[:i] else c for i, c in enumerate(columns)])
    if table.shape == (1, 1):
        value = table.iat[0, 0]
        st.metric(table.columns[0], f"{value:,.2f}".removesuffix(".00") if isinstance(value, float) else str(value))
        return
    st.dataframe(table, hide_index=True)
    if cut:
        st.caption("Only the first 200 rows are shown.")
    if table.shape[1] == 2 and 2 < len(table) <= 40 and pd.api.types.is_numeric_dtype(table.iloc[:, 1]):
        st.bar_chart(table, x=table.columns[0], y=table.columns[1], horizontal=len(table) > 12)


def show_answer(a):
    if a["status"] == "no data":
        st.info("The shop's data does not have this information.")
    elif a["status"] == "not sure":
        st.warning(f"**Not sure.** The AI tried {a['tries']} times, but there were not {AGREE} accepted queries with the same "
                   "result. So no answer is shown.")
    else:
        show(*run(a["sql"]))
        st.caption(f"{a['votes']} of {a['tries']} tries gave this result.")
    with st.expander("SQL written by the AI"):
        seen = set()
        for query in a["queries"]:
            if query["sql"] not in seen:
                seen.add(query["sql"])
                st.code(query["sql"], language="sql", wrap_lines=True)
                if query["rejected"]:
                    st.caption(f"❌ Rejected by the code: {query['rejected']}")


st.set_page_config(page_title="Ask Your Data", page_icon="🔎", layout="centered")
st.title("🔎 Ask Your Data")
st.write("Ask a question about a fictional shop in plain English. A small AI model writes the SQL, the code checks it, "
         "and the database does the maths. If the AI does not agree with itself, you get \"Not sure\" instead of a number.")

ask, write, test = st.tabs(["Ask", "Try to break it", "Test results"])

with ask:
    if model_is_here():
        with st.form("ask"):
            question = st.text_input("Your question", max_chars=300, placeholder="Which city had the most orders in 2026?")
            if st.form_submit_button("Ask") and question.strip():
                with st.spinner("The AI is writing SQL. This takes 10 to 40 seconds on a laptop."):
                    try:
                        show_answer(answer(question.strip()))
                    except requests.RequestException as error:
                        st.error(f"The AI model did not answer: {error}")
    else:
        st.caption("The AI model runs on a laptop, not on this free server. Here you can open the questions it answered in "
                   "my tests. The SQL below is the AI's own, and it runs live on the database.")
        recorded = {q["question"]: q for q in TEST["questions"] + PRACTICE["questions"]}
        picked = recorded[st.selectbox("Question", recorded)]
        show_answer(picked)
        if picked["status"] != "not sure" and not picked["right"]:
            st.error("This answer is wrong. I keep the mistakes in the demo. The right query:")
            st.code(picked["gold_sql"], language="sql", wrap_lines=True)

with write:
    st.write("This box uses the same checks as the AI's SQL. Try to change or delete something.")
    sql = st.text_area("SQL", "DELETE FROM orders", max_chars=2000)
    if sql.strip():
        try:
            show(*run(sql))
        except Blocked as error:
            st.error(str(error))
    st.caption("Tables: sales, products, customers, orders, order_items")

with test:
    st.write(f"{S['questions']} questions that I kept aside while I wrote the prompt. Each result is compared with the result of my own SQL.")
    a, b, c = st.columns(3)
    a.metric("Answered", f"{S['answered']} of {S['questions']}")
    b.metric("Of these, right", f"{S['answered_right']} of {S['answered']}")
    c.metric("First query alone, right", f"{S['first_try_right']} of {S['questions']}")
    st.dataframe(pd.DataFrame([{
        "Question": q["question"],
        "Result": "not sure" if q["status"] == "not sure" else "right" if q["right"] else "WRONG",
        "Same result": f"{q['votes']} of {q['tries']}", "Seconds": q["seconds"]} for q in TEST["questions"]]), hide_index=True)

st.caption(f"Model: {MODEL}, running locally with Ollama. All data is fictional. "
           "[Code on GitHub](https://github.com/FatimaShiraz05/ask-your-data-sql)")
