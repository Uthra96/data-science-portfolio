# Learning log: building the Aurum Bank AI Analytics Brain

Each lesson explains one idea, then gives you a task. Fill in the "My notes" sections in your own
words: that's what you'll say in interviews.

---

## Lesson 1: Real data, and why the sources matter

### 1. What we're building
An AI assistant can write SQL, but it doesn't know a business. Ask "What is our churn rate?" and it
must guess which table to use, what "churn" means and which rows to exclude. The **brain** is a folder
of context files that replaces those guesses with facts. Same AI, far more correct answers, and we
prove it with an evaluation.

### 2. Why these six sources
| Source | What it gives Aurum Bank | Why this one |
| --- | --- | --- |
| Berka (PKDD'99) | Customers, accounts, ~1M transactions, loans, cards, districts | The only well-known public dataset from a **real bank** with all core tables linked by IDs |
| BANKING77 | What customers ask a banking chatbot (77 intents) | Widely used benchmark for banking intent detection |
| CFPB complaints | Real complaints about US banks and fintechs, with narratives | Official US government data; covers companies on your target list |
| UCI Bank Marketing | Calls with real durations and outcomes | Gives us a real basis for Average Handle Time |
| ULB Credit Card Fraud | Card transactions labeled fraud / genuine | The standard public fraud dataset |
| FRED | Interest rates, unemployment, saving rate | Economic context for trends |

### 3. The honest limit
No bank publishes one customer's transactions **and** chats **and** complaints **and** fraud cases:
privacy law forbids it. So Berka is the backbone, and in Phase 2 we attach the other sources to Berka
customers using simple, written-down rules. Every value is real; only those links are assigned. Saying
this clearly in interviews shows good data judgment.

### 4. What `download_data.py` does
- Connects to each source (a public database server, GitHub, a government API, UCI, OpenML, FRED).
- Saves each table as a **Parquet** file in `data/raw/<source>/`. Parquet is a compressed column format, much smaller and faster than CSV.
- Writes `data/raw/manifest.json`, a record of where each file came from, its license, row counts and download time. This is **data lineage**: being able to say exactly where every number came from.

---

### Your task for Lesson 1
1. In the VS Code terminal (venv active, inside `ai-analytics-brain`):
   ```bash
   pip install -r requirements.txt
   python src/download_data.py
   ```
2. Copy the printed output (row counts, any FAILED lines) and send it to Claude.
3. Open `data/raw/manifest.json` and read it.
4. Look at one table:
   ```python
   import pandas as pd
   df = pd.read_parquet("data/raw/banking77/train.parquet")
   print(df.sample(10))
   print(df["intent"].value_counts().head(10))
   ```

### My notes
- What the brain is, in my words:
- Why Berka is the backbone:
- What I'd say about the assigned links in an interview:
