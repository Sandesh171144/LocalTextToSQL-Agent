"""Text-to-SQL agent: schema -> generate -> validate -> execute -> explain."""
import logging
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import ollama

MODEL = "qwen2.5:1.5b"
MAX_ROWS = 200
TIMEOUT_SECONDS = 5
MAX_ATTEMPTS = 3
log = logging.getLogger("sql_agent")


def connect(db_path):
    """Open the database read-only, so writes fail even if validation is wrong."""
    path = Path(db_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Database not found: {path}")
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def read_schema(db_path):
    """Describe tables, keys and sample text values for the model."""
    parts = []
    with closing(connect(db_path)) as con:
        tables = con.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view') "
            "AND name NOT LIKE 'sqlite_%'").fetchall()
        for (table,) in tables:
            lines = []
            for _, col, ctype, _, _, pk in con.execute(f"PRAGMA table_info({quote(table)})"):
                line = f"  {col} {ctype}" + (" PRIMARY KEY" if pk else "")
                if "TEXT" in ctype.upper():
                    values = [r[0] for r in con.execute(
                        f"SELECT DISTINCT {quote(col)} FROM {quote(table)} "
                        f"WHERE {quote(col)} IS NOT NULL LIMIT 9")]
                    if values and len(values) <= 8:
                        line += " -- values: " + ", ".join(repr(v)[:40] for v in values)
                    elif values:
                        line += f" -- example: {repr(values[0])[:40]}"
                lines.append(line)
            for fk in con.execute(f"PRAGMA foreign_key_list({quote(table)})"):
                lines.append(f"  -- {table}.{fk[3]} joins {fk[2]}.{fk[4]}")
            parts.append(f"TABLE {table}\n" + "\n".join(lines))
    return "\n\n".join(parts)


def ask_llm(system, user):
    response = ollama.chat(
        model=MODEL,
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": user}],
        options={"temperature": 0, "num_ctx": 4096},
    )
    return response["message"]["content"].strip()


def extract_sql(text):
    fenced = re.search(r"```(?:sql)?\s*(.*?)```", text, re.S | re.I)
    if fenced:
        text = fenced.group(1)
    else:
        start = re.search(r"^\s*(SELECT|WITH)\b", text, re.M | re.I)
        if start:
            text = text[start.start():].split("\n\n")[0]
    return text.strip().rstrip(";").strip()


def generate_sql(question, schema, previous=None, error=None):
    system = (
        "You write SQLite queries. Reply with ONE SELECT query in a ```sql block, "
        "with no explanation. Use only tables and columns from the schema. "
        "Use JOINs on the listed keys. Give calculated columns clear aliases. "
        "If the schema cannot answer the question, reply CANNOT_ANSWER.\n"
        "Example: 'top 3 most expensive items' on items(name, price) -> "
        "```sql\nSELECT name, price FROM items ORDER BY price DESC LIMIT 3\n```"
    )
    user = f"Schema:\n{schema}\n\nQuestion: {question}"
    if error:
        user += f"\n\nYour previous query:\n{previous}\nfailed with: {error}\nFix it."
    return ask_llm(system, user)


def authorizer(action, arg1, arg2, db_name, trigger):
    """Allow reading only. SQLite calls this while compiling each statement."""
    if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() == "load_extension":
        return sqlite3.SQLITE_DENY
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ,
               sqlite3.SQLITE_FUNCTION, 33}  # 33 = recursive CTE
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


def run_safely(db_path, sql):
    """Validate with EXPLAIN, then execute with a time limit and row cap."""
    if not re.match(r"\s*(SELECT|WITH)\b", sql, re.I):
        raise ValueError("Only SELECT queries are allowed.")
    with closing(connect(db_path)) as con:
        con.set_authorizer(authorizer)
        deadline = time.monotonic() + TIMEOUT_SECONDS
        con.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
        con.execute("EXPLAIN " + sql)  # checks syntax, names and permissions
        cursor = con.execute(sql)      # sqlite3 rejects multiple statements
        columns = [d[0] for d in cursor.description]
        rows = cursor.fetchmany(MAX_ROWS + 1)
    return columns, rows[:MAX_ROWS], len(rows) > MAX_ROWS


def explain(question, sql, columns, rows, truncated):
    if not rows:
        return "The query ran, but no rows matched your question."
    data = [dict(zip(columns, r)) for r in rows[:20]]
    note = " Only part of the result is shown to you." if truncated or len(rows) > 20 else ""
    return ask_llm(
        "Answer the question in 1-3 plain sentences using only the data given. "
        "Do not invent numbers or do new calculations." + note,
        f"Question: {question}\nSQL: {sql}\nRows returned: {len(rows)}\nData: {data}",
    )


def answer(question, db_path):
    """Run the whole pipeline. Always returns a dict the UI can display."""
    result = {"question": question, "attempts": [], "ok": False}
    try:
        if not question.strip() or len(question) > 500:
            raise ValueError("Ask a question of 1 to 500 characters.")
        schema = read_schema(db_path)
        sql, error = None, None
        for _ in range(MAX_ATTEMPTS):
            reply = generate_sql(question, schema, sql, error)
            if "CANNOT_ANSWER" in reply:
                result["message"] = "This database doesn't seem to hold that information. Try rephrasing."
                return result
            sql = extract_sql(reply)
            try:
                columns, rows, truncated = run_safely(db_path, sql)
            except (sqlite3.Error, sqlite3.Warning, ValueError) as exc:
                error = str(exc)
                result["attempts"].append((sql, error))
                log.warning("Rejected SQL %r: %s", sql, error)
                continue
            result.update(ok=True, sql=sql, columns=columns, rows=rows, truncated=truncated)
            try:
                result["message"] = explain(question, sql, columns, rows, truncated)
            except Exception as exc:
                log.exception("Explanation failed")
                result["message"] = f"Results are below, but the explanation failed: {exc}"
            return result
        result["message"] = "I couldn't write a valid, safe query. Name the table or column you mean and try again."
    except Exception as exc:
        log.exception("Agent failed")
        result["message"] = f"Something went wrong: {exc}. Check that Ollama is running and the database path is correct."
    return result
