"""Kalshi prediction markets: traded odds for each upcoming Fed decision (public data, no key).
Snapshot data: each refresh stores today's odds, so history builds up going forward."""
from __future__ import annotations

from datetime import date

import pandas as pd

from ..http import get

URL = "https://api.elections.kalshi.com/trade-api/v2/events"
BP = {("Cut", ">25"): -50, ("Cut", "25"): -25, ("Hike", "0"): 0, ("Hike", "25"): 25, ("Hike", ">25"): 50}
MONTHS = {m: i for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}


def _when(ticker: str) -> tuple[int, int]:
    code = ticker.split("-")[-1]                      # e.g. 26DEC
    return 2000 + int(code[:2]), MONTHS.get(code[2:], 0)


def meetings(payload: dict) -> list[dict]:
    out = []
    for e in payload.get("events", []):
        raw = {}
        for m in e.get("markets", []):
            (side, size), = (m.get("custom_strike") or {"?": "?"}).items()
            bp = BP.get((side, str(size)))
            if bp is None:
                continue
            bid, ask = float(m.get("yes_bid_dollars") or 0), float(m.get("yes_ask_dollars") or 0)
            raw[bp] = raw.get(bp, 0) + ((bid + ask) / 2 if ask else bid)
        tot = sum(raw.values())
        if not tot:
            continue
        p = {bp: v / tot for bp, v in raw.items()}
        out.append({"event": e["event_ticker"], "when": _when(e["event_ticker"]),
                    "probs": {"hike": sum(v for b, v in p.items() if b > 0), "hold": p.get(0, 0.0),
                              "cut": sum(v for b, v in p.items() if b < 0)},
                    "exp_bp": sum(b * v for b, v in p.items())})
    return sorted(out, key=lambda x: x["when"])


def metric(payload: dict, sid: str) -> float | None:
    m = meetings(payload)
    if not m:
        return None
    _, horizon, what = sid.split(":")
    if horizon == "next":
        return m[0]["exp_bp"] if what == "exp_bp" else m[0]["probs"][what[2:]]
    return sum(x["exp_bp"] for x in m[:3])


def fetch(ind, start: date | None = None) -> pd.Series:
    payload = get(URL, params={"series_ticker": "KXFEDDECISION", "status": "open", "with_nested_markets": "true"}).json()
    v = metric(payload, ind.source_id)
    return pd.Series(dtype=float) if v is None else pd.Series([v], index=[pd.Timestamp(date.today())]) * ind.scale
