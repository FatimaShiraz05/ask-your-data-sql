# Ask Your Data

[![CI](https://github.com/FatimaShiraz05/ask-your-data-sql/actions/workflows/ci.yml/badge.svg)](https://github.com/FatimaShiraz05/ask-your-data-sql/actions/workflows/ci.yml)

**🔴 Live demo: [fatima-ask-your-data.streamlit.app](https://fatima-ask-your-data.streamlit.app)** (opens the recorded test questions: the AI's SQL runs live, but the AI model itself needs a laptop)

**▶ Animated demo, no install: [fatimashiraz05.github.io/ask-your-data-sql](https://fatimashiraz05.github.io/ask-your-data-sql/)** (replay of a real tested run)

Ask a question about a shop in plain English and get the answer from its database. A small AI model on a normal laptop writes the SQL. Code checks the SQL before and after it runs, and the database does all the maths.

If the AI does not agree with itself, you get "Not sure" instead of a number.

![A question and its answer](screenshots/ask.png)

## Results

I wrote 30 questions with my own SQL as the right answer, kept them aside, and ran them once after the code was finished.

| | |
|---|---|
| Answered | 27 of 30 |
| Of these, right | **25 of 27** |
| "Not sure" | 3 of 30 |
| For comparison: the first query of the AI alone | 25 of 30 right, so 5 wrong answers instead of 2 |
| Questions the data cannot answer, such as "How much tax did we pay?" | 4 of 4 recognised |
| Time per question on a laptop without a graphics card (i5-1235U, 8 GB) | 24 seconds on average |

**The two mistakes:**
- "What percentage of the 2025 profit came from Appliances?" The AI calculated the profit margin of Appliances instead. This is a wrong number that looks right.
- "What is the difference between the 2025 revenue and the 2026 revenue?" It said that the data does not have this.

**The first version was not good enough.** It only counted votes. On an earlier set of 30 questions it answered 21, and just 15 were right: the AI could repeat the same mistake three times. Those mistakes became the checks below. The 30 old questions are now practice questions, and the numbers above come from new ones.

All questions, queries and mistakes are in [`results_test.json`](results_test.json).

## How it works

```
question -> AI writes SQL -> is it allowed? -> run read-only -> does it fit the question? -> vote -> answer
                  ^                                                  |
                  +------------ one correction, with the reason -----+
```

1. **The AI writes one query.** The model is `qwen2.5-coder:1.5b` in Ollama. It sees the table names and some example values, never the results.
2. **Only reading is allowed.** The database file is opened read-only, SQLite's authorizer blocks everything except `SELECT` and a short list of functions, and a query stops after 2 seconds. `DELETE`, `DROP`, `ATTACH`, `PRAGMA` and two statements in one are tested and blocked.
3. **Does the query fit the question?** Some examples:
   - A city, product or year in the question must be in the query.
   - A date that nobody asked for is rejected.
   - "More than RM 4,000 in total" needs `HAVING SUM(...)`, not `WHERE`.
   - An empty or zero result is rejected.
4. **One correction.** A rejected query goes back to the AI with the reason.
5. **Vote.** The AI tries up to 5 times. An answer needs 3 accepted queries with the same result.

![Trying to delete data](screenshots/blocked.png)

## Limits

- A wrong answer is still possible, as the first mistake above shows. The app always shows the SQL, so someone who knows SQL can check it.
- Zero is never accepted as an answer. "How many air fryers did we sell in Ipoh last week?" gives "Not sure" if the right answer is 0.
- The checks know this shop: its cities, products and tables. Another database needs its own description and lists in `analyst.py`.
- 30 questions is a small test, and I wrote them myself. Questions from real users would be harder.
- English only.

## Run it

Install [Ollama](https://ollama.com), then:

```bash
ollama pull qwen2.5-coder:1.5b
pip install -r requirements.txt
streamlit run app.py
```

Without Ollama the app still works: it shows the recorded answers from my tests, and you can write your own SQL.

```bash
pytest                      # 33 tests, no AI needed
python evaluate.py test     # asks the AI all 30 questions, about 12 minutes
```

## Files

| File | What it does |
|---|---|
| `analyst.py` | Prompt, read-only guard, checks, correction and vote |
| `evaluate.py` | Runs the questions and compares the results with my SQL |
| `questions.csv` | 45 practice and 30 test questions with the right SQL |
| `make_database.py` | Builds the shop database, always with the same data |
| `app.py` | Streamlit app |

The shop, its customers and its sales are fictional.
