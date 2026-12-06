"""
Phase 2, Step 2b: attach the other real sources to Aurum Bank customers
=======================================================================

Run AFTER src/build_database.py. Adds these tables to data/aurum.duckdb:

    complaints            Capital One's real CFPB complaints (Aurum's "twin" bank),
                          sampled to a realistic rate and assigned to customers who
                          hold the product the complaint is about
    industry_complaints   CFPB complaints for 24 peer banks/fintechs (benchmark only,
                          NOT linked to Aurum customers)
    chatbot_queries       BANKING77 customer messages with their real intent labels,
                          assigned to Aurum account holders, dated 2024-2025
    marketing_calls       UCI Bank Marketing calls (real durations and outcomes),
                          assigned to customers in the same age band, dated 2023-2025
    card_transactions     ULB card transactions with real fraud labels (20% stratified
                          sample: fraud rate unchanged), assigned to account holders
    macro_us_monthly      FRED US interest rate, unemployment and saving rate, 2020-2025

Rules are fixed and repeatable (no randomness between runs): assignments use
DuckDB's hash() of the record ID, so every run gives the same result.
Every rule is documented in context/data_lineage.md.

Run (from the ai-analytics-brain folder):
    python src/link_sources.py
"""

from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "aurum.duckdb"

TWIN_BRAND = "Capital One"
COMPLAINT_RATE_PER_YEAR = 0.03      # ~3% of product holders file a complaint per year
COMPLAINT_YEARS = ("2024-01-01", "2025-12-31")
CHAT_WINDOW = ("2024-01-01", 730)   # start date, number of days
FRAUD_SAMPLE_PCT = 20               # keep 20% of fraud AND 20% of genuine -> same fraud rate
FRAUD_WINDOW_START = "2025-09-01"   # the source covers 2 days of card activity
CALL_YEAR_SHIFT = 15                # UCI calls May 2008 - Nov 2010 -> May 2023 - Nov 2025


def raw(path: str) -> str:
    p = RAW / path
    if not p.exists():
        raise SystemExit(f"Missing {p}. Run: python src/download_data.py")
    return f"read_parquet('{p.as_posix()}')"


STEPS = {}

# --------------------------------------------------------------------------- helper views
STEPS["_eligible (helper)"] = """
CREATE OR REPLACE TEMP VIEW owners AS
    SELECT h.customer_id, MIN(a.opened_date) AS since
    FROM account_holders h JOIN accounts a USING (account_id)
    WHERE h.role = 'owner'
    GROUP BY 1;

CREATE OR REPLACE TEMP VIEW eligible AS
    SELECT 'deposit' AS product_group, customer_id, since FROM owners
    UNION ALL
    SELECT 'credit_card', customer_id, MIN(issued_date) FROM cards GROUP BY 2
    UNION ALL
    SELECT 'loan', h.customer_id, MIN(l.start_date)
    FROM loans l JOIN account_holders h ON h.account_id = l.account_id AND h.role = 'owner'
    GROUP BY 2;
"""

# --------------------------------------------------------------------------- complaints (twin bank)
STEPS["complaints"] = f"""
CREATE OR REPLACE TEMP VIEW twin AS
    SELECT *,
        CAST(date_received AS DATE) AS received_date,
        CASE
            WHEN product IN ('Checking or savings account',
                             'Money transfer, virtual currency, or money service') THEN 'deposit'
            WHEN product IN ('Credit card', 'Credit card or prepaid card')         THEN 'credit_card'
            WHEN product IN ('Vehicle loan or lease', 'Debt collection',
                             'Payday loan, title loan, personal loan, or advance loan') THEN 'loan'
        END AS product_group
    FROM {raw('cfpb/complaints.parquet')}
    WHERE brand = '{TWIN_BRAND}'
      AND CAST(date_received AS DATE) BETWEEN DATE '{COMPLAINT_YEARS[0]}' AND DATE '{COMPLAINT_YEARS[1]}';

-- how many complaints each product group should get: 3% of holders per year, 2 years
CREATE OR REPLACE TEMP VIEW targets AS
    SELECT product_group, CAST(ROUND(COUNT(*) * {COMPLAINT_RATE_PER_YEAR} * 2) AS INTEGER) AS n
    FROM eligible GROUP BY 1;

CREATE OR REPLACE TABLE complaints AS
WITH sampled AS (
    SELECT t.* FROM twin t JOIN targets g USING (product_group)
    QUALIFY ROW_NUMBER() OVER (PARTITION BY product_group ORDER BY hash(complaint_id)) <= g.n
)
SELECT
    s.complaint_id,
    e.customer_id,
    s.received_date,
    s.product_group,
    s.product,
    s.sub_product,
    s.issue,
    s.sub_issue,
    s.submitted_via,
    CAST(s.date_sent_to_company AS DATE) AS sent_to_company_date,
    s.company_response_to_consumer      AS company_response,
    s.company_public_response,
    s.timely_response = 'Yes'           AS is_timely_response,
    s.tags
FROM sampled s
JOIN eligible e ON e.product_group = s.product_group AND e.since <= s.received_date
QUALIFY ROW_NUMBER() OVER (PARTITION BY s.complaint_id ORDER BY hash(concat(s.complaint_id, '-', e.customer_id))) = 1;
"""

# --------------------------------------------------------------------------- industry benchmark
STEPS["industry_complaints"] = f"""
CREATE OR REPLACE TABLE industry_complaints AS
SELECT
    complaint_id,
    brand                               AS company_group,
    company                             AS company_name,
    CAST(date_received AS DATE)         AS received_date,
    product, sub_product, issue, sub_issue, state, submitted_via,
    company_response_to_consumer        AS company_response,
    timely_response = 'Yes'             AS is_timely_response
FROM {raw('cfpb/complaints.parquet')}
WHERE brand <> '{TWIN_BRAND}';
"""

# --------------------------------------------------------------------------- chatbot queries
STEPS["chatbot_queries"] = f"""
CREATE OR REPLACE TABLE chatbot_queries AS
WITH q AS (
    SELECT
        ROW_NUMBER() OVER () AS rn, text, intent, split
    FROM (SELECT * FROM {raw('banking77/train.parquet')}
          UNION ALL SELECT * FROM {raw('banking77/test.parquet')})
),
dated AS (
    SELECT *,
        DATE '{CHAT_WINDOW[0]}' + CAST(hash(concat('day-', rn)) % {CHAT_WINDOW[1]} AS INTEGER) AS query_date
    FROM q
)
SELECT
    'Q' || LPAD(CAST(d.rn AS VARCHAR), 6, '0') AS query_id,
    o.customer_id,
    d.query_date,
    d.text                                     AS message_text,
    d.intent,
    d.split                                    AS benchmark_split
FROM dated d
JOIN owners o ON o.since <= d.query_date
QUALIFY ROW_NUMBER() OVER (PARTITION BY d.rn ORDER BY hash(concat(d.rn, '-', o.customer_id))) = 1;
"""

# --------------------------------------------------------------------------- marketing calls
STEPS["marketing_calls"] = f"""
CREATE OR REPLACE TABLE marketing_calls AS
WITH src AS (
    SELECT ROW_NUMBER() OVER () AS rn, *,
        CASE month WHEN 'jan' THEN 1 WHEN 'feb' THEN 2 WHEN 'mar' THEN 3 WHEN 'apr' THEN 4
                   WHEN 'may' THEN 5 WHEN 'jun' THEN 6 WHEN 'jul' THEN 7 WHEN 'aug' THEN 8
                   WHEN 'sep' THEN 9 WHEN 'oct' THEN 10 WHEN 'nov' THEN 11 WHEN 'dec' THEN 12 END AS m,
        CASE day_of_week WHEN 'mon' THEN 1 WHEN 'tue' THEN 2 WHEN 'wed' THEN 3
                         WHEN 'thu' THEN 4 WHEN 'fri' THEN 5 END AS dow
    FROM {raw('bank_mkt/calls.parquet')}
),
-- the source file is in date order (May 2008 - Nov 2010): a month that goes backwards = new year
yr AS (
    SELECT *, 2008 + SUM(CASE WHEN m < prev_m THEN 1 ELSE 0 END) OVER (ORDER BY rn) AS orig_year
    FROM (SELECT *, LAG(m, 1, m) OVER (ORDER BY rn) AS prev_m FROM src)
),
dated AS (
    SELECT *,
        make_date(CAST(orig_year + {CALL_YEAR_SHIFT} AS BIGINT), CAST(m AS BIGINT), 1) AS month_start
    FROM yr
),
day AS (
    SELECT *,
        month_start + CAST(((dow - isodow(month_start) + 7) % 7) + 7 * (hash(concat('wk-', rn)) % 4) AS INTEGER) AS d0
    FROM dated
),
calls AS (
    SELECT *,
        CASE WHEN month(d0) <> m THEN d0 - 7 ELSE d0 END AS call_date,
        CASE WHEN age < 26 THEN '18-25' WHEN age < 36 THEN '26-35' WHEN age < 46 THEN '36-45'
             WHEN age < 56 THEN '46-55' WHEN age < 66 THEN '56-65' ELSE '66+' END AS age_band
    FROM day
),
cust AS (
    SELECT o.customer_id, o.since,
        CASE WHEN a < 26 THEN '18-25' WHEN a < 36 THEN '26-35' WHEN a < 46 THEN '36-45'
             WHEN a < 56 THEN '46-55' WHEN a < 66 THEN '56-65' ELSE '66+' END AS age_band
    FROM (SELECT o.*, date_diff('year', c.birth_date, DATE '2024-07-01') AS a
          FROM owners o JOIN customers c USING (customer_id)) o
)
SELECT
    'MC' || LPAD(CAST(c.rn AS VARCHAR), 6, '0') AS call_id,
    k.customer_id,
    c.call_date,
    c.contact                     AS contact_channel,
    c.duration                    AS duration_seconds,
    c.campaign                    AS contacts_this_campaign,
    NULLIF(c.pdays, 999)          AS days_since_previous_campaign,
    c.previous                    AS previous_contacts,
    c.poutcome                    AS previous_outcome,
    c.y = 'yes'                   AS subscribed_term_deposit,
    c.age_band                    AS caller_age_band_in_source
FROM calls c
JOIN cust k ON k.age_band = c.age_band AND k.since <= c.call_date
QUALIFY ROW_NUMBER() OVER (PARTITION BY c.rn ORDER BY hash(concat(c.rn, '-', k.customer_id))) = 1;
"""

# --------------------------------------------------------------------------- card transactions with fraud labels
STEPS["card_transactions"] = f"""
CREATE OR REPLACE TABLE card_transactions AS
WITH src AS (
    SELECT ROW_NUMBER() OVER () AS rn, * FROM {raw('fraud/card_transactions.parquet')}
),
sampled AS (   -- same % from fraud and genuine rows, so the fraud rate stays real
    SELECT * FROM src WHERE hash(concat('s-', rn)) % 100 < {FRAUD_SAMPLE_PCT}
),
o AS (SELECT customer_id, ROW_NUMBER() OVER (ORDER BY customer_id) - 1 AS idx, COUNT(*) OVER () AS n FROM owners)
SELECT
    'CT' || LPAD(CAST(s.rn AS VARCHAR), 6, '0')                     AS card_txn_id,
    o.customer_id,
    TIMESTAMP '{FRAUD_WINDOW_START} 00:00:00' + to_seconds(CAST(s.Time AS BIGINT)) AS txn_ts,
    s.Amount                                                        AS amount_eur,
    s.Class = 1                                                     AS is_fraud,
    COLUMNS('^V[0-9]+$')
FROM sampled s
JOIN o ON o.idx = hash(concat('c-', s.rn)) % o.n;
"""

# --------------------------------------------------------------------------- macro
STEPS["macro_us_monthly"] = f"""
CREATE OR REPLACE TABLE macro_us_monthly AS
SELECT CAST(month AS DATE) AS month, fed_funds_rate, unemployment_rate, personal_saving_rate
FROM {raw('fred/macro_monthly.parquet')}
WHERE CAST(month AS DATE) BETWEEN DATE '2020-01-01' AND DATE '2025-12-01'
ORDER BY 1;
"""


def main():
    if not DB.exists():
        raise SystemExit("Run python src/build_database.py first.")
    con = duckdb.connect(str(DB))
    print(f"Linking sources into {DB}\n")
    for name, sql in STEPS.items():
        con.execute(sql)
        if not name.startswith("_"):
            n = con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            print(f"  {name:<22} {n:>10,} rows")

    checks = {
        "complaints not linked to a customer": "SELECT COUNT(*) FROM complaints WHERE customer_id IS NULL",
        "chat queries before account opened": "SELECT COUNT(*) FROM chatbot_queries q JOIN owners o USING (customer_id) WHERE q.query_date < o.since",
        "card complaints from non-card holders": "SELECT COUNT(*) FROM complaints c WHERE product_group = 'credit_card' AND customer_id NOT IN (SELECT customer_id FROM cards)",
    }
    print("\nIntegrity checks (all should be 0):")
    for label, q in checks.items():
        print(f"  {label:<40} {con.execute(q).fetchone()[0]:>6}")

    fr_src = con.execute(f"SELECT AVG(Class) * 100 FROM {raw('fraud/card_transactions.parquet')}").fetchone()[0]
    fr_new = con.execute("SELECT AVG(is_fraud::INT) * 100 FROM card_transactions").fetchone()[0]
    print(f"\nFraud rate: source {fr_src:.3f}%  vs  Aurum sample {fr_new:.3f}% (should be close)")
    print("\nComplaints by product group:")
    for row in con.execute("SELECT product_group, COUNT(*) FROM complaints GROUP BY 1 ORDER BY 2 DESC").fetchall():
        print(f"  {row[0]:<14} {row[1]:>5}")
    con.close()
    print("\nDone.")


if __name__ == "__main__":
    main()
