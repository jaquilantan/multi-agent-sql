"""Three agents that turn a question into a SQL query, plus the single call they're compared with.

The method follows MAC-SQL (Wang et al., COLING 2025). This is a small teaching version
of the workflow, not the authors' code.
"""
import os
import re
import sqlite3
import threading
import time

MODEL = os.environ.get("SQL_AGENT_MODEL", "claude-haiku-4-5")
PRICE = {"input": 1.00 / 1e6, "output": 5.00 / 1e6}   # Claude Haiku 4.5, USD per token, November 2026
usage = {"input": 0, "output": 0}
_lock = threading.Lock()
_client = None


def cost():
    return usage["input"] * PRICE["input"] + usage["output"] * PRICE["output"]


def ask_llm(prompt, system="", temperature=0.0, max_tokens=1200):
    """One call to Claude. Needs ANTHROPIC_API_KEY in the environment."""
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic(max_retries=5)
    extra = {"system": system} if system else {}
    r = _client.messages.create(model=MODEL, max_tokens=max_tokens, temperature=temperature,
                                messages=[{"role": "user", "content": prompt}], **extra)
    with _lock:
        usage["input"] += r.usage.input_tokens
        usage["output"] += r.usage.output_tokens
    return "".join(b.text for b in r.content if b.type == "text").strip()


# ---------- helpers ----------

def build_prompt(blocks):
    return "\n\n".join(f"[{label}]\n{text.strip()}" for label, text in blocks)


def extract_sql(text):
    match = re.search(r"```sql\s*(.*?)```", text, re.I | re.S)
    if not match:
        raise ValueError("No SQL block in the model's answer")
    return match.group(1).strip().rstrip(";") + ";"


def describe_schema(con):
    lines = []
    tables = con.execute("SELECT name FROM sqlite_master WHERE type='table' "
                         "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
    for (table,) in tables:
        cols = con.execute(f'PRAGMA table_info("{table}")').fetchall()
        lines.append(f"Table {table}: " + ", ".join(f"{c[1]} ({c[2]})" for c in cols))
        for fk in con.execute(f'PRAGMA foreign_key_list("{table}")'):
            lines.append(f"Foreign key: {table}.{fk[3]} -> {fk[2]}.{fk[4]}")
    return "\n".join(lines)


def run_sql(con, sql, timeout=30):
    """Run one read-only SELECT. Returns (columns, rows, error)."""
    sql = sql.strip().rstrip(";")
    if not re.match(r"(SELECT|WITH)\b", sql, re.I):
        return None, None, "Blocked: only SELECT queries are allowed."
    deadline = time.time() + timeout
    con.execute("PRAGMA query_only = ON")
    con.set_progress_handler(lambda: int(time.time() > deadline), 10000)
    try:
        cur = con.execute(sql)            # sqlite3 refuses more than one statement
        return [d[0] for d in cur.description], cur.fetchall(), None
    except (sqlite3.Error, sqlite3.Warning) as e:
        return None, None, str(e)
    finally:
        con.set_progress_handler(None, 0)


# ---------- the agents ----------

def selector(question, schema):
    """Agent 1: keep only the tables that matter."""
    answer = ask_llm(build_prompt([
        ("ROLE", "You are the Selector agent in a Text-to-SQL multi-agent system."),
        ("DATABASE SCHEMA", schema),
        ("USER QUESTION", question),
        ("TASK", "Select only the tables, columns, and foreign-key relationships relevant to answering the question."),
        ("OUTPUT RULES", "Return a concise schema description only. Do not write SQL. Do not invent tables or columns."),
    ]), system="Be precise. Only use the provided database schema.")
    return answer or schema


def decomposer(question, schema, temperature=0.0):
    """Agent 2: break the question up and write one query."""
    return extract_sql(ask_llm(build_prompt([
        ("ROLE", "You are the Decomposer agent in a Text-to-SQL system."),
        ("DATABASE SCHEMA", schema),
        ("USER QUESTION", question),
        ("TASK", "Break the question into short subquestions, then generate one SQLite query."),
        ("OUTPUT RULES", "Return your reasoning briefly, followed by exactly one SQL query inside a ```sql code block.\n"
                         "Use only tables and columns in the supplied schema.\nDo not execute the SQL."),
    ]), system="Generate a valid SQLite SELECT query. Keep the output concise.", temperature=temperature))


def refiner(question, schema, sql, error):
    """Agent 3: read the database's error and repair the query."""
    return extract_sql(ask_llm(build_prompt([
        ("ROLE", "You are the Refiner agent in a Text-to-SQL multi-agent system."),
        ("DATABASE SCHEMA", schema),
        ("ORIGINAL QUESTION", question),
        ("PREVIOUS SQL", sql),
        ("EXECUTION ERROR", error),
        ("TASK", "Correct the SQL execution error so the query answers the original question.\n"
                 "Preserve the original question's intent and the query's existing logic wherever possible.\n"
                 "Make only the changes necessary to fix the error."),
        ("IMPORTANT RULES",
         "1. You MUST answer the ORIGINAL QUESTION exactly as written.\n"
         "2. Do NOT reinterpret the question or change it into a different task.\n"
         "3. Preserve the requested output columns and level of detail.\n"
         "4. Preserve aggregation, GROUP BY, HAVING, filtering, JOINs, and sorting unless a specific change is necessary to fix the error.\n"
         "5. Use only tables and columns present in the database schema.\n"
         "6. If the SQL is already correct and the error is unrelated to the query, do not invent unnecessary changes."),
        ("OUTPUT RULES", "Return one SQLite SELECT query in a ```sql code block.\n"
                         "Do not include INSERT, UPDATE, DELETE, DROP, or other write operations."),
    ]), system="Fix SQL using the supplied error and schema. Do not invent database objects."))


def repair_until_it_runs(con, question, schema, sql, rounds=2):
    history = []
    for attempt in range(rounds + 1):
        _, _, error = run_sql(con, sql)
        history.append((sql, error))
        if error is None or attempt == rounds:
            return sql, history
        sql = refiner(question, schema, sql, error)


# ---------- the setups that were compared ----------

def with_hint(question, hint):
    return f"{question}\nEvidence: {hint}" if hint else question


def single_call(con, question, schema, hint="", temperature=0.0):
    blocks = [("ROLE", "You translate questions into SQLite queries."),
              ("DATABASE SCHEMA", schema), ("USER QUESTION", question)]
    if hint:
        blocks.append(("EVIDENCE", hint))
    blocks.append(("OUTPUT RULES", "You may reason briefly. End with exactly one SQLite SELECT query inside a ```sql code block."))
    return extract_sql(ask_llm(build_prompt(blocks), temperature=temperature))


def three_agents(con, question, schema, hint=""):
    question = with_hint(question, hint)
    kept = selector(question, schema)
    return repair_until_it_runs(con, question, kept, decomposer(question, kept))[0]


def majority(con, queries):
    """Group queries by the rows they return. The biggest group wins."""
    groups = {}
    for sql in queries:
        _, rows, error = run_sql(con, sql)
        if error is None:                 # a query that fails gets no vote
            groups.setdefault(frozenset(rows), []).append(sql)
    if groups:
        return max(groups.values(), key=len)[0]
    return queries[0] if queries else None


def sample(make, k=5):
    out = []
    for _ in range(k):
        try:
            out.append(make())
        except ValueError:                # the answer had no SQL in it
            pass
    return out


def single_call_vote(con, question, schema, hint=""):
    return majority(con, sample(lambda: single_call(con, question, schema, hint, temperature=0.7)))


def three_agents_vote(con, question, schema, hint=""):
    question = with_hint(question, hint)
    kept = selector(question, schema)
    return majority(con, sample(lambda: repair_until_it_runs(
        con, question, kept, decomposer(question, kept, temperature=0.7))[0]))
