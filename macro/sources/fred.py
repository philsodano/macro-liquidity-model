"""FRED via the public CSV endpoint (no API key) and ALFRED for point-in-time vintages."""
from __future__ import annotations

import io
import re
from datetime import date, datetime

import pandas as pd

from ..http import get

CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv"
ALFRED = "https://alfred.stlouisfed.org/graph/alfredgraph.csv"


def parse_csv(text: str) -> pd.Series:
    df = pd.read_csv(io.StringIO(text), dtype=str)
    s = pd.to_numeric(df.iloc[:, 1], errors="coerce")
    s.index = pd.to_datetime(df.iloc[:, 0])
    return s.dropna().astype(float)


def parse_updated(html: str) -> datetime | None:
    d = re.search(r'updated-date">\s*([A-Za-z]{3} \d{1,2}, \d{4})', html)
    if not d:
        return None
    t = re.search(r'updated-time">\s*(\d{1,2}:\d{2} [AP]M)', html)
    txt = d.group(1) + (" " + t.group(1) if t else " 12:00 AM")
    return datetime.strptime(txt, "%b %d, %Y %I:%M %p")


def fetch(ind, start: date | None = None) -> pd.Series:
    params = {"id": ind.source_id}
    if start:
        params["cosd"] = pd.Timestamp(start).strftime("%Y-%m-%d")
    s = parse_csv(get(CSV, params=params).text)
    return s * ind.scale


def last_updated(source_id: str) -> datetime | None:
    try:
        return parse_updated(get(f"https://fred.stlouisfed.org/series/{source_id}", retries=1).text)
    except RuntimeError:
        return None


def fetch_vintage(source_id: str, vintage_date: date) -> pd.Series:
    """Series as it was published on vintage_date (ALFRED)."""
    params = {"id": source_id, "vintage_date": pd.Timestamp(vintage_date).strftime("%Y-%m-%d")}
    return parse_csv(get(ALFRED, params=params).text)


def parse_first_release(text: str, vintages: list[str]) -> tuple[pd.Series, pd.Series]:
    """Multi-vintage ALFRED CSV (one column per vintage, oldest first) → first published value per observation,
    and the vintage date it first appeared in."""
    df = pd.read_csv(io.StringIO(text), dtype=str)
    idx = pd.to_datetime(df.iloc[:, 0])
    vals, seen = {}, {}
    for i, d in enumerate(idx):
        for j, v in enumerate(df.iloc[i, 1:].tolist()):
            x = pd.to_numeric(v, errors="coerce")
            if pd.notna(x):
                vals[d], seen[d] = float(x), pd.Timestamp(vintages[j])
                break
    return pd.Series(vals, dtype=float).sort_index(), pd.Series(seen).sort_index()


def first_release(source_id: str, start: str, end: str, chunk: int = 20) -> tuple[pd.Series, pd.Series]:
    """First-release history from month-end ALFRED vintages (no API key). Values first seen in an earlier
    vintage win; a revision published in the same month as the first release is not separated."""
    dates = [d.strftime("%Y-%m-%d") for d in pd.date_range(start, end, freq="ME")]
    vals, seen = pd.Series(dtype=float), pd.Series(dtype="datetime64[ns]")
    for k in range(0, len(dates), chunk):
        part = dates[k:k + chunk]
        params = {"id": ",".join([source_id] * len(part)), "vintage_date": ",".join(part)}
        try:
            v, s = parse_first_release(get(ALFRED, params=params, retries=1).text, part)
        except RuntimeError:
            continue  # no vintages for this stretch (series history on ALFRED starts later)
        new = v.index.difference(vals.index)
        vals, seen = pd.concat([vals, v[new]]).sort_index(), pd.concat([seen, s[new]]).sort_index()
    return vals, seen
