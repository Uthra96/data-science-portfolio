"""
Phase 2: build the Aurum Bank database (data/aurum.duckdb)
==========================================================

Reads the raw Parquet files from data/raw/ and creates clean, analysis-ready
tables in one DuckDB database.

Step 2a (this version): the core bank tables from Berka
    - Czech codes translated to English (e.g. PRIJEM -> credit)
    - Clear column names (e.g. A11 -> avg_salary)
    - Dates shifted forward by 27 years (1993-1998 -> 2020-2025), so the bank's
      history lines up with the other sources. Day/month stay the same.
    - Amounts stay in the original currency: Czech koruna (CZK)

Step 2b (next): attach chatbot queries, complaints, service calls and fraud
cases to Aurum customers (src/link_sources.py).

Run (from the ai-analytics-brain folder):
    python src/build_database.py
"""

from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "aurum.duckdb"
YEAR_SHIFT = 27  # 1993 -> 2020, 1998 -> 2025


def berka(table: str) -> str:
    path = RAW / "berka" / f"{table}.parquet"
    if not path.exists():
        raise SystemExit(f"Missing {path}. Run: python src/download_data.py berka")
    return f"read_parquet('{path.as_posix()}')"


def shift(col: str) -> str:
    """Move a date forward by YEAR_SHIFT years (Feb 29 becomes Feb 28)."""
    return f"CAST({col} + INTERVAL {YEAR_SHIFT} YEAR AS DATE)"


def clean(col: str) -> str:
    """Trim text and turn blanks into NULL."""
    return f"NULLIF(TRIM({col}), '')"


SQL = {
    # ------------------------------------------------------------------ districts
    "districts": f"""
        SELECT
            district_id,
            A2  AS district_name,
            A3  AS region,
            A4  AS inhabitants,
            A5  AS municipalities_under_500,
            A6  AS municipalities_500_1999,
            A7  AS municipalities_2000_9999,
            A8  AS municipalities_10000_plus,
            A9  AS num_cities,
            A10 AS urban_ratio_pct,
            A11 AS avg_salary_czk,
            A12 AS unemployment_rate_2022,     -- originally 1995, shifted with the timeline
            A13 AS unemployment_rate_2023,     -- originally 1996
            A14 AS entrepreneurs_per_1000,
            A15 AS crimes_2022,                -- originally 1995
            A16 AS crimes_2023                 -- originally 1996
        FROM {berka('district')}
    """,
    # ------------------------------------------------------------------ customers
    "customers": f"""
        SELECT
            client_id                         AS customer_id,
            CASE gender WHEN 'F' THEN 'female' WHEN 'M' THEN 'male' ELSE gender END AS gender,
            {shift('birth_date')}             AS birth_date,
            district_id                       AS home_district_id
        FROM {berka('client')}
    """,
    # ------------------------------------------------------------------ accounts
    "accounts": f"""
        SELECT
            account_id,
            district_id                       AS branch_district_id,
            CASE TRIM(frequency)
                WHEN 'POPLATEK MESICNE'   THEN 'monthly'
                WHEN 'POPLATEK TYDNE'     THEN 'weekly'
                WHEN 'POPLATEK PO OBRATU' THEN 'after_each_transaction'
                ELSE {clean('frequency')}
            END                               AS statement_frequency,
            {shift('date')}                   AS opened_date
        FROM {berka('account')}
    """,
    # ------------------------------------------------------------------ account_holders (disposition)
    "account_holders": f"""
        SELECT
            disp_id                           AS holder_id,
            client_id                         AS customer_id,
            account_id,
            CASE TRIM(type) WHEN 'OWNER' THEN 'owner' WHEN 'DISPONENT' THEN 'authorized_user'
                            ELSE LOWER(TRIM(type)) END AS role
        FROM {berka('disp')}
    """,
    # ------------------------------------------------------------------ transactions
    "transactions": f"""
        SELECT
            trans_id                          AS transaction_id,
            account_id,
            {shift('date')}                   AS transaction_date,
            CASE TRIM(type) WHEN 'PRIJEM' THEN 'credit' ELSE 'debit' END AS direction,
            CASE TRIM(operation)
                WHEN 'VYBER KARTOU'    THEN 'card_withdrawal'
                WHEN 'VKLAD'           THEN 'cash_deposit'
                WHEN 'PREVOD Z UCTU'   THEN 'transfer_in_from_other_bank'
                WHEN 'VYBER'           THEN 'cash_withdrawal'
                WHEN 'PREVOD NA UCET'  THEN 'transfer_out_to_other_bank'
                ELSE {clean('operation')}
            END                               AS operation,
            amount                            AS amount_czk,
            CASE WHEN TRIM(type) = 'PRIJEM' THEN amount ELSE -amount END AS signed_amount_czk,
            balance                           AS balance_after_czk,
            CASE TRIM(k_symbol)
                WHEN 'POJISTNE'    THEN 'insurance_payment'
                WHEN 'SLUZBY'      THEN 'statement_fee'
                WHEN 'UROK'        THEN 'interest_credited'
                WHEN 'SANKC. UROK' THEN 'penalty_interest'
                WHEN 'SIPO'        THEN 'household_payment'
                WHEN 'DUCHOD'      THEN 'pension'
                WHEN 'UVER'        THEN 'loan_payment'
                ELSE {clean('k_symbol')}
            END                               AS purpose,
            {clean('bank')}                   AS partner_bank,
            TRY_CAST(account AS BIGINT)       AS partner_account
        FROM {berka('trans')}
    """,
    # ------------------------------------------------------------------ loans
    "loans": f"""
        SELECT
            loan_id,
            account_id,
            {shift('date')}                   AS start_date,
            amount                            AS amount_czk,
            duration                          AS duration_months,
            payments                          AS monthly_payment_czk,
            status                            AS status_code,
            CASE status
                WHEN 'A' THEN 'finished_paid'
                WHEN 'B' THEN 'finished_defaulted'
                WHEN 'C' THEN 'running_on_track'
                WHEN 'D' THEN 'running_in_debt'
            END                               AS status,
            status IN ('A', 'B')              AS is_finished,
            status IN ('B', 'D')              AS is_problem_loan
        FROM {berka('loan')}
    """,
    # ------------------------------------------------------------------ cards
    "cards": f"""
        SELECT
            c.card_id,
            c.disp_id                         AS holder_id,
            d.client_id                       AS customer_id,
            d.account_id,
            LOWER(TRIM(c.type))               AS card_type,
            {shift('c.issued')}               AS issued_date
        FROM {berka('card')} c
        JOIN {berka('disp')} d USING (disp_id)
    """,
    # ------------------------------------------------------------------ standing_orders
    "standing_orders": f"""
        SELECT
            order_id                          AS standing_order_id,
            account_id,
            {clean('bank_to')}                AS recipient_bank,
            account_to                        AS recipient_account,
            amount                            AS amount_czk,
            CASE TRIM(k_symbol)
                WHEN 'POJISTNE' THEN 'insurance_payment'
                WHEN 'SIPO'     THEN 'household_payment'
                WHEN 'LEASING'  THEN 'leasing'
                WHEN 'UVER'     THEN 'loan_payment'
                ELSE {clean('k_symbol')}
            END                               AS purpose
        FROM {berka('order')}
    """,
}


def main():
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB))
    print(f"Building {DB}\n")
    for name, query in SQL.items():
        con.execute(f"CREATE OR REPLACE TABLE {name} AS {query}")
        n = con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        print(f"  {name:<18} {n:>10,} rows")

    # quick integrity checks: every link should find its parent row
    checks = {
        "transactions without an account": "SELECT COUNT(*) FROM transactions t LEFT JOIN accounts a USING (account_id) WHERE a.account_id IS NULL",
        "account holders without a customer": "SELECT COUNT(*) FROM account_holders h LEFT JOIN customers c USING (customer_id) WHERE c.customer_id IS NULL",
        "accounts without an owner": "SELECT COUNT(*) FROM accounts a WHERE NOT EXISTS (SELECT 1 FROM account_holders h WHERE h.account_id = a.account_id AND h.role = 'owner')",
        "untranslated transaction codes": "SELECT COUNT(*) FROM transactions WHERE operation NOT LIKE '%\\_%' ESCAPE '\\' OR (purpose IS NOT NULL AND purpose NOT LIKE '%\\_%' ESCAPE '\\' AND purpose <> 'pension')",
    }
    print("\nIntegrity checks (all should be 0):")
    for label, q in checks.items():
        print(f"  {label:<36} {con.execute(q).fetchone()[0]:>6}")

    lo, hi = con.execute("SELECT MIN(transaction_date), MAX(transaction_date) FROM transactions").fetchone()
    print(f"\nTransaction dates: {lo} to {hi}")
    con.close()
    print("Done.")


if __name__ == "__main__":
    main()
