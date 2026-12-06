"""
Phase 1: download the real public datasets behind Aurum Bank
============================================================

Every table in this project comes from a real, public source. This script
downloads each one into data/raw/<source>/ as Parquet files and writes
data/raw/manifest.json (source URL, license, row counts, download time).

Sources
-------
1. berka      - Real anonymized Czech bank data, PKDD'99 Financial (CTU relational repository)
2. banking77  - 13,083 banking customer-service queries with 77 intents (PolyAI, CC BY 4.0)
3. cfpb       - US consumer complaints about fintech companies (CFPB, CC0)
4. bank_mkt   - Bank telemarketing calls with call durations (UCI, CC BY 4.0)
5. fraud      - Labeled credit card fraud transactions (ULB, via OpenML)
6. fred       - US interest rates, unemployment and saving rate (FRED, St. Louis Fed)

Each source runs on its own: if one fails, the others still download.

Run (from the ai-analytics-brain folder):
    python src/download_data.py               # all sources
    python src/download_data.py cfpb fred     # only some sources
"""

from __future__ import annotations

import io
import json
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
HEADERS = {"User-Agent": "aurum-ai-brain/1.0 (portfolio project; github.com/Uthra96)"}
TIMEOUT = 120


def get(url, **kw):
    r = requests.get(url, headers=HEADERS, timeout=TIMEOUT, **kw)
    r.raise_for_status()
    return r


def save(df: pd.DataFrame, source: str, name: str) -> int:
    out = RAW / source
    out.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out / f"{name}.parquet", index=False)
    print(f"    saved {source}/{name}.parquet  ({len(df):,} rows, {df.shape[1]} columns)")
    return len(df)


# ---------------------------------------------------------------------------
# 1. Berka / PKDD'99 Financial (real Czech bank, 1993-1998)
# ---------------------------------------------------------------------------
BERKA_TABLES = ["account", "card", "client", "disp", "district", "loan", "order", "trans"]


def download_berka():
    """Public read-only MariaDB server run by Czech Technical University.
    Credentials are published on https://relational.fel.cvut.cz/dataset/Financial"""
    import pymysql

    con = pymysql.connect(host="relational.fel.cvut.cz", port=3306, user="guest",
                          password="ctu-relational", database="financial", connect_timeout=30)
    rows = {}
    try:
        for t in BERKA_TABLES:
            df = pd.read_sql(f"SELECT * FROM `{t}`", con)
            rows[t] = save(df, "berka", t)
    finally:
        con.close()
    return {"url": "https://relational.fel.cvut.cz/dataset/Financial",
            "license": "Public research dataset (PKDD'99 Discovery Challenge)", "rows": rows}


# ---------------------------------------------------------------------------
# 2. BANKING77 customer-service queries
# ---------------------------------------------------------------------------
def download_banking77():
    base = "https://raw.githubusercontent.com/PolyAI-LDN/task-specific-datasets/master/banking_data"
    rows = {}
    for split in ["train", "test"]:
        df = pd.read_csv(io.StringIO(get(f"{base}/{split}.csv").text))
        df = df.rename(columns={"category": "intent"})
        df["split"] = split
        rows[split] = save(df, "banking77", split)
    return {"url": "https://github.com/PolyAI-LDN/task-specific-datasets", "license": "CC BY 4.0",
            "rows": rows}


# ---------------------------------------------------------------------------
# 3. CFPB Consumer Complaint Database (fintech companies, last 3 years)
# ---------------------------------------------------------------------------
CFPB_ZIP_URL = "https://files.consumerfinance.gov/ccdb/complaints.csv.zip"  # official bulk file (~1 GB)
CFPB_DATE_MIN, CFPB_DATE_MAX = "2023-12-01", "2026-11-30"
# company name patterns (case-insensitive regular expressions)
CFPB_COMPANIES = {
    "Chime": r"\bchime\b", "SoFi": r"\bsofi\b", "PayPal": r"\bpaypal\b", "Block (Cash App)": r"^block,? inc",
    "Robinhood": r"\brobinhood\b", "American Express": r"\bamerican express\b", "Capital One": r"\bcapital one\b",
    "Ally": r"\bally (financial|bank)\b", "Discover": r"\bdiscover (bank|financial)\b", "Synchrony": r"\bsynchrony\b",
    "Varo": r"\bvaro\b", "Upstart": r"\bupstart\b", "Dave": r"^dave,? inc", "Affirm": r"\baffirm\b",
    "Klarna": r"\bklarna\b", "Coinbase": r"\bcoinbase\b", "Wells Fargo": r"\bwells fargo\b",
    "JPMorgan Chase": r"\bjpmorgan chase\b", "Bank of America": r"\bbank of america\b", "Citibank": r"\bciti(bank|group)\b",
    "Intuit / Credit Karma": r"\b(intuit|credit karma)\b", "Goldman Sachs": r"\bgoldman sachs\b",
    "Navy Federal": r"\bnavy federal\b", "U.S. Bank": r"\bu\.s\. ban(k|corp)\b", "Truist": r"\btruist\b",
}


def _download_file(url, dest):
    """Stream a large file to disk with a simple progress counter (skips if already downloaded)."""
    if dest.exists() and dest.stat().st_size > 0:
        print(f"    using existing {dest.name} ({dest.stat().st_size / 1e6:,.0f} MB)")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, headers=HEADERS, stream=True, timeout=TIMEOUT) as r:
        r.raise_for_status()
        done = 0
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)
                done += len(chunk)
                if done % (100 << 20) < (1 << 20):
                    print(f"    downloaded {done / 1e6:,.0f} MB...")
    tmp.rename(dest)


def _snake(c):
    return c.strip().lower().replace(" ", "_").replace("-", "_").replace("?", "")


def download_cfpb():
    import re

    zip_path = RAW / "cfpb" / "complaints.csv.zip"
    _download_file(CFPB_ZIP_URL, zip_path)
    patterns = {k: re.compile(v, re.IGNORECASE) for k, v in CFPB_COMPANIES.items()}

    def brand(name):
        for k, p in patterns.items():
            if isinstance(name, str) and p.search(name):
                return k
        return None

    kept = []
    with zipfile.ZipFile(zip_path) as z:
        csv_name = next(n for n in z.namelist() if n.endswith(".csv"))
        reader = pd.read_csv(z.open(csv_name), chunksize=250_000, dtype=str)
        for i, chunk in enumerate(reader, 1):
            chunk.columns = [_snake(c) for c in chunk.columns]
            d = chunk["date_received"]
            chunk = chunk[(d >= CFPB_DATE_MIN) & (d <= CFPB_DATE_MAX)]
            chunk = chunk.assign(brand=chunk["company"].map(brand))
            kept.append(chunk[chunk["brand"].notna()])
            print(f"    scanned {i * 250_000:,} rows, kept {sum(len(k) for k in kept):,}")
    df = pd.concat(kept, ignore_index=True)
    if df.empty:
        raise RuntimeError("no matching complaints found")
    print("\n    complaints by company:")
    for b, n in df["brand"].value_counts().items():
        print(f"      {b:<24} {n:>8,}")
    rows = save(df, "cfpb", "complaints")
    return {"url": CFPB_ZIP_URL, "license": "CC0 (public domain)", "rows": {"complaints": rows},
            "filters": {"date_received": [CFPB_DATE_MIN, CFPB_DATE_MAX], "companies": list(CFPB_COMPANIES)}}


# ---------------------------------------------------------------------------
# 4. UCI Bank Marketing (calls with real durations)
# ---------------------------------------------------------------------------
def download_bank_marketing():
    outer = zipfile.ZipFile(io.BytesIO(get("https://archive.ics.uci.edu/static/public/222/bank+marketing.zip").content))
    inner_name = next(n for n in outer.namelist() if n.endswith("bank-additional.zip"))
    inner = zipfile.ZipFile(io.BytesIO(outer.read(inner_name)))
    csv_name = next(n for n in inner.namelist() if n.endswith("bank-additional-full.csv"))
    df = pd.read_csv(inner.open(csv_name), sep=";")
    df.columns = [c.replace(".", "_") for c in df.columns]
    rows = save(df, "bank_mkt", "calls")
    return {"url": "https://archive.ics.uci.edu/dataset/222/bank+marketing", "license": "CC BY 4.0",
            "rows": {"calls": rows}}


# ---------------------------------------------------------------------------
# 5. ULB Credit Card Fraud (OpenML dataset 1597)
# ---------------------------------------------------------------------------
def _read_arff(text):
    lines = text.splitlines()
    cols, start = [], 0
    for i, line in enumerate(lines):
        low = line.strip().lower()
        if low.startswith("@attribute"):
            cols.append(line.split()[1].strip("'\""))
        if low.startswith("@data"):
            start = i + 1
            break
    return pd.read_csv(io.StringIO("\n".join(lines[start:])), header=None, names=cols)


def download_fraud():
    desc = get("https://api.openml.org/api/v1/json/data/1597").json()["data_set_description"]
    df = None
    if desc.get("parquet_url"):
        try:
            df = pd.read_parquet(io.BytesIO(get(desc["parquet_url"]).content))
        except Exception as e:
            print(f"    parquet failed ({e}); trying ARFF")
    if df is None:
        df = _read_arff(get(desc["url"]).text)
    df.columns = [c.strip("'\"") for c in df.columns]
    df["Class"] = df["Class"].astype(str).str.strip("'\"").astype(int)
    rows = save(df, "fraud", "card_transactions")
    return {"url": "https://www.openml.org/d/1597", "license": "Open Database License (ODbL)",
            "rows": {"card_transactions": rows}}


# ---------------------------------------------------------------------------
# 6. FRED macro series
# ---------------------------------------------------------------------------
FRED_SERIES = {"FEDFUNDS": "fed_funds_rate", "UNRATE": "unemployment_rate", "PSAVERT": "personal_saving_rate"}


def download_fred():
    merged = None
    for sid, name in FRED_SERIES.items():
        df = pd.read_csv(io.StringIO(get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": sid}).text))
        df.columns = ["month", name]
        df[name] = pd.to_numeric(df[name], errors="coerce")
        merged = df if merged is None else merged.merge(df, on="month", how="outer")
    merged["month"] = pd.to_datetime(merged["month"])
    rows = save(merged.sort_values("month"), "fred", "macro_monthly")
    return {"url": "https://fred.stlouisfed.org/", "license": "Public data (FRED terms of use)",
            "rows": {"macro_monthly": rows}, "series": list(FRED_SERIES)}


SOURCES = {"berka": download_berka, "banking77": download_banking77, "cfpb": download_cfpb,
           "bank_mkt": download_bank_marketing, "fraud": download_fraud, "fred": download_fred}


def main():
    wanted = sys.argv[1:] or list(SOURCES)
    RAW.mkdir(parents=True, exist_ok=True)
    manifest_path = RAW / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    failed = []
    for name in wanted:
        print(f"\n[{name}] downloading...")
        try:
            info = SOURCES[name]()
            info["downloaded_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            manifest[name] = info
        except Exception as e:
            print(f"  FAILED: {type(e).__name__}: {e}")
            failed.append(name)
    manifest_path.write_text(json.dumps(manifest, indent=2, default=str))
    print(f"\nManifest written to {manifest_path}")
    print("Done." if not failed else f"Finished with failures: {', '.join(failed)} (re-run: python src/download_data.py {' '.join(failed)})")


if __name__ == "__main__":
    main()
