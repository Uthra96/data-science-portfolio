# Data lineage: where every Aurum Bank table comes from

Aurum Bank is an imaginary bank built from **real public data**. This file says exactly where
each table comes from and what was changed. The AI must read this before drawing conclusions that
combine tables.

## The one rule to remember
- **Native links are real.** customers, accounts, account_holders, transactions, loans, cards,
  standing_orders and districts come from one real bank (Berka) and are linked by real IDs.
- **Assigned links are not.** complaints, chatbot_queries, marketing_calls and card_transactions
  hold real records from other organizations, attached to Aurum customers by the fixed rules
  below. The values are real; *which customer* a record belongs to is assigned.
- So: findings **within** a table are real. Findings that depend on an assigned link
  (e.g. "customers who complained had lower balances") are **illustrative only** and must be
  labeled that way in any answer.

## Tables

| Table | Source | Native or assigned | What was changed |
| --- | --- | --- | --- |
| customers | Berka `client` (PKDD'99, real Czech bank) | Native | Gender spelled out; birth dates shifted +27 years |
| districts | Berka `district` | Native | Columns A2-A16 renamed; 1995/1996 figures relabeled 2022/2023 |
| accounts | Berka `account` | Native | Czech codes translated; dates +27 years |
| account_holders | Berka `disp` | Native | OWNER -> owner, DISPONENT -> authorized_user |
| transactions | Berka `trans` (~1.06M rows) | Native | Czech codes translated; signed amount added; dates +27 years; amounts in CZK |
| loans | Berka `loan` | Native | Status A-D translated; dates +27 years |
| cards | Berka `card` + `disp` | Native | Linked to customer and account; dates +27 years |
| standing_orders | Berka `order` | Native | Purpose codes translated |
| complaints | CFPB complaints about **Capital One** (Aurum's "twin" bank), 2024-2025 | Assigned | Sampled to ~3% of product holders per year; each complaint assigned to a customer who held that product (deposit / credit card / loan) before the complaint date |
| industry_complaints | CFPB complaints about 24 peer banks and fintechs, Dec 2023 - Nov 2026 | Not linked | Benchmark only: compare Aurum (= Capital One pattern) with peers |
| chatbot_queries | BANKING77 (PolyAI), 13,083 messages with 77 intent labels | Assigned | Each message given a date in 2024-2025 and an account owner whose account was open by then |
| marketing_calls | UCI Bank Marketing (Portuguese bank, May 2008 - Nov 2010) | Assigned | Dates shifted +15 years keeping month and weekday; each call assigned to a customer in the same age band; source economic indicators dropped |
| card_transactions | ULB Credit Card Fraud (Sept 2013, 2 days) | Assigned | 20% stratified sample (fraud rate unchanged); timestamps placed on Sep 1-2, 2025; amounts stay in EUR; V1-V28 are anonymized PCA features from the source |
| macro_us_monthly | FRED (St. Louis Fed) | Joined by month | US data, 2020-2025; context only (Aurum's own data is Czech) |

## Known limits
- Berka covers 1993-1998 (shown as 2020-2025). Currency is Czech koruna (CZK) for bank tables,
  EUR for card_transactions.
- The current CFPB bulk file has **no complaint narrative text**; text analysis uses
  chatbot_queries.message_text instead.
- marketing_calls are **outbound sales calls**, so Average Handle Time measured on them is
  "outbound call handle time", not inbound support.
- BANKING77 messages carry no resolution or satisfaction data; don't infer them.
- All assignments are repeatable: the same inputs always give the same links (hash-based).
