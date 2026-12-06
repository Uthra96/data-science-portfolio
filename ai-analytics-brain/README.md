# Aurum Bank AI Analytics Brain

An AI analytics assistant for **Aurum Bank**, an imaginary bank built entirely from **real public data**:
customers, accounts, transactions, loans, cards, chatbot queries, complaints, service calls and fraud cases.

The "brain" is a set of context files (business context, data dictionary, KPI definitions, table
relationships, data quirks, tested SQL) plus a library of reusable analysis playbooks. With it, an AI
assistant such as GitHub Copilot or Claude can answer plain-English business questions correctly and
repeat past analyses on request. An evaluation set measures accuracy **without vs with** the brain.

> Status: **Phase 1 of 7: downloading the real data**

## Data sources (all real, all public)

| Aurum table | Source | License |
| --- | --- | --- |
| customers, accounts, transactions, loans, cards, standing orders, districts | [PKDD'99 Financial ("Berka")](https://relational.fel.cvut.cz/dataset/Financial): real anonymized Czech bank data | Public research dataset |
| chatbot_queries | [BANKING77](https://github.com/PolyAI-LDN/task-specific-datasets) (PolyAI): 13,083 banking queries, 77 intents | CC BY 4.0 |
| complaints | [CFPB Consumer Complaint Database](https://www.consumerfinance.gov/data-research/consumer-complaints/) | CC0 |
| service_calls | [UCI Bank Marketing](https://archive.ics.uci.edu/dataset/222/bank+marketing): calls with real durations | CC BY 4.0 |
| fraud_transactions | [ULB Credit Card Fraud](https://www.openml.org/d/1597) | ODbL |
| macro_rates | [FRED](https://fred.stlouisfed.org/), St. Louis Fed | Public data |

**How one customer base is formed:** Berka is the backbone; its clients, accounts and transactions are
natively linked. Records from the other sources are attached to Berka customers by documented rules
(see `context/data_lineage.md`, Phase 2). All values are real; the customer links on attached tables
are assigned. Findings that cross an assigned link are treated as illustrative, not as real behavior.

## Quick start

```bash
cd ai-analytics-brain
pip install -r requirements.txt
python src/download_data.py      # Phase 1: downloads all sources into data/raw/
```

## Project phases

1. Download the real data *(now)*
2. Build one DuckDB database and link sources to customers
3. Write the context layer (business context, dictionary, metrics, relationships, quirks, SQL examples)
4. Connect the AI (Copilot / Claude instructions + a query tool)
5. Build the analysis skill library
6. Evaluate: BIRD benchmark questions + custom questions, scored without vs with the brain
7. Publish results
