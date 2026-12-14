# Ask your database

A local text-to-SQL agent using Ollama (`qwen2.5:1.5b`) and Streamlit.

## Run it

Put `agent.py`, `app.py`, `seed_db.py` and `requirements.txt` in one folder (Python 3.9+), then:

    ollama pull qwen2.5:1.5b
    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    streamlit run app.py

Open http://localhost:8501. A sample `shop.db` is created on first run.
To use your own data, enter the path to a SQLite file in the sidebar.

## How it works

question → read schema → model writes SQL → validate → execute → model explains

If a query fails, the error goes back to the model (up to 3 attempts).

## Safety

- The database is opened read-only.
- SQLite's authorizer permits only read operations.
- One statement per query, 5 second limit, 200 row cap.

## Limits

- A 1.5B model can write SQL that runs but answers the wrong question. Check the SQL shown.
- Its written explanation can be wrong. The result table is the reliable output.
- Each question is independent (no follow-ups).
- Large schemas will overflow the model's context; keep to a handful of tables.
- SQLite only. There is no login, so run it on your own machine only.
