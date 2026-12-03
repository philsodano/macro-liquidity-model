from datetime import date

import pandas as pd
import pytest

from macro.sources import fred, kalshi
from macro.store import Store

CSV = ("observation_date,PAYEMS_20260831,PAYEMS_20260930,PAYEMS_20261031\n"
       "2026-07-01,158858,158913,158882\n2026-08-01,,159075,159015\n2026-09-01,,,159044\n")


def test_first_release_from_multi_vintage_csv():
    vals, seen = fred.parse_first_release(CSV, ["2026-08-31", "2026-09-30", "2026-10-31"])
    assert vals.loc["2026-07-01"] == 158858 and vals.loc["2026-08-01"] == 159075
    assert seen.loc["2026-08-01"] == pd.Timestamp("2026-09-30")


def test_history_backfill_keeps_current_and_feeds_as_of(tmp_path):
    st = Store(tmp_path)
    st.write("X", pd.Series([158882.0, 159015.0], index=pd.to_datetime(["2026-07-01", "2026-08-01"])), date(2026, 11, 23))
    n = st.write_history("X", pd.Series([158858.0, 159075.0], index=pd.to_datetime(["2026-07-01", "2026-08-01"])),
                         pd.Series(pd.to_datetime(["2026-08-31", "2026-09-30"]), index=pd.to_datetime(["2026-07-01", "2026-08-01"])))
    assert n == 2
    assert st.read("X").loc["2026-07-01"] == 158882.0              # current values untouched
    assert st.read("X", as_of=date(2026, 9, 1)).to_dict() == {pd.Timestamp("2026-07-01"): 158858.0}
    assert st.read("X", as_of=date(2026, 10, 15)).loc["2026-08-01"] == 159075.0
    assert st.write_history("X", pd.Series([158858.0], index=pd.to_datetime(["2026-07-01"])),
                            pd.Series(pd.to_datetime(["2026-08-31"]), index=pd.to_datetime(["2026-07-01"]))) == 0


EVENTS = {"events": [
    {"event_ticker": "KXFEDDECISION-26DEC", "markets": [
        {"custom_strike": {"Cut": ">25"}, "yes_bid_dollars": "0.0000", "yes_ask_dollars": "0.0100"},
        {"custom_strike": {"Cut": "25"}, "yes_bid_dollars": "0.0000", "yes_ask_dollars": "0.0100"},
        {"custom_strike": {"Hike": "0"}, "yes_bid_dollars": "0.0100", "yes_ask_dollars": "0.0200"},
        {"custom_strike": {"Hike": "25"}, "yes_bid_dollars": "0.9400", "yes_ask_dollars": "0.9500"},
        {"custom_strike": {"Hike": ">25"}, "yes_bid_dollars": "0.0400", "yes_ask_dollars": "0.0500"}],
     "markets_close": "2026-12-09"},
    {"event_ticker": "KXFEDDECISION-27JAN", "markets": [
        {"custom_strike": {"Hike": "0"}, "yes_bid_dollars": "0.3400", "yes_ask_dollars": "0.3500"},
        {"custom_strike": {"Hike": "25"}, "yes_bid_dollars": "0.6000", "yes_ask_dollars": "0.6100"},
        {"custom_strike": {"Cut": "25"}, "yes_bid_dollars": "0.0200", "yes_ask_dollars": "0.0300"}]}]}


def test_kalshi_meeting_probabilities():
    m = kalshi.meetings(EVENTS)
    assert [x["event"] for x in m] == ["KXFEDDECISION-26DEC", "KXFEDDECISION-27JAN"]
    dec = m[0]
    assert sum(dec["probs"].values()) == pytest.approx(1.0)
    assert dec["probs"]["hike"] == pytest.approx(0.99 * (0.945 + 0.045) / (0.005 + 0.005 + 0.015 + 0.945 + 0.045) / 0.99, abs=0.01)
    assert dec["exp_bp"] == pytest.approx(25.7, abs=1.0)
    assert kalshi.metric(EVENTS, "fed:next:p_hike") == pytest.approx(dec["probs"]["hike"])
    assert kalshi.metric(EVENTS, "fed:3m:exp_bp") == pytest.approx(dec["exp_bp"] + m[1]["exp_bp"])
