"""Web UI. Run with: streamlit run app.py"""
import logging
from pathlib import Path

import pandas as pd
import streamlit as st

import agent
from seed_db import create_sample_db

logging.basicConfig(filename="agent.log", level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
SAMPLE = Path(__file__).with_name("shop.db")
if not SAMPLE.exists():
    create_sample_db(SAMPLE)

st.set_page_config(page_title="Ask your database", page_icon="🗃️", layout="wide")
st.title("Ask your database")
st.caption(f"Plain-language questions, answered by {agent.MODEL} on your own computer. Read-only.")

history = st.session_state.setdefault("history", [])

with st.sidebar:
    db_path = st.text_input("SQLite database file", str(SAMPLE))
    try:
        st.subheader("What's in it")
        st.code(agent.read_schema(db_path), language="sql")
    except Exception as exc:
        st.error(f"Can't read this database: {exc}")
    if st.button("Clear history"):
        history.clear()

question = st.chat_input("For example: who are the top 5 customers by total spend?")
if question:
    with st.spinner("Writing and checking the query…"):
        history.append(agent.answer(question, db_path))

if not history:
    st.info("Try: “How many orders were cancelled?” or “Which product category earns the most?”")

for item in history:
    with st.chat_message("user"):
        st.text(item["question"])
    with st.chat_message("assistant"):
        st.text(item["message"])  # plain text: model output is not rendered as Markdown
        if item["ok"]:
            frame = pd.DataFrame(item["rows"], columns=item["columns"])
            st.dataframe(frame, hide_index=True)
            if item["truncated"]:
                st.warning(f"Showing the first {agent.MAX_ROWS} rows.")
            with st.expander("SQL used (check that it matches your question)"):
                st.code(item["sql"], language="sql")
        if item["attempts"]:
            with st.expander(f"Rejected attempts: {len(item['attempts'])}"):
                for sql, error in item["attempts"]:
                    st.code(sql, language="sql")
                    st.text(error)
