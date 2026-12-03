"""CLI: python -m macro refresh|build|report|all"""
from __future__ import annotations

import argparse
import sys
import warnings
from datetime import date

from .registry import load_registry, load_settings
from .store import Store


def cmd_refresh(args) -> int:
    store, reg, settings = Store(), load_registry(), load_settings()
    ids = args.ids.split(",") if args.ids else None
    rep = __import__("macro.refresh", fromlist=["refresh"]).refresh(
        store, reg, settings, today=date.today(), only_due=not args.force, ids=ids,
        log=lambda sid, r: print(f"{r['status']:>9}  {sid:<22} +{r['new_obs']:<6} {r['error'] or ''}", flush=True))
    failed = [k for k, v in rep.items() if v["status"] == "failed"]
    print(f"\n{len(rep)} series: {sum(v['status'] == 'updated' for v in rep.values())} updated, {len(failed)} failed")
    return 0


def cmd_build(args) -> int:
    from .snapshot import build_snapshot
    as_of = date.fromisoformat(args.as_of) if args.as_of else None
    snap = build_snapshot(Store(), load_registry(), load_settings(), today=date.today(), as_of=as_of,
                          research=not args.no_research, write=not as_of)
    q = snap["data_quality"]["counts"]
    sc = snap["scenarios"]["final"]
    print(f"snapshot {snap['meta']['as_of']} ({snap['meta']['mode']}): base {sc['base']}% / bull {sc['bull']}% / "
          f"bear {sc['bear']}% · data {q} · {len(snap['changes']['items'])} changes vs {snap['changes']['previous_date']}")
    if not as_of:
        from .render.dashboard import render_dashboard
        from .render.report import load_reports
        out = render_dashboard(snap, load_reports())
        print(f"dashboard written: {out}")
    return 0


def cmd_report(args) -> int:
    import json
    from .registry import ROOT
    from .render.dashboard import render_dashboard
    from .render.report import load_reports, render_report, write_report
    snap = json.loads((ROOT / "site" / "snapshot.json").read_text())
    d = snap["meta"]["as_of"]
    prev_files = sorted(p for p in (ROOT / "history" / "snapshots").glob("*.json") if p.stem < d)
    prev = json.loads(prev_files[-1].read_text()) if prev_files else None
    notes_p = ROOT / "notes" / f"{d}.md"
    rep = render_report(snap, prev, notes_p.read_text() if notes_p.exists() else None)
    out = write_report(rep)
    render_dashboard(snap, load_reports())
    print(f"report written: {out}" + (" (with analyst notes)" if notes_p.exists() else ""))
    return 0


def cmd_vintages(args) -> int:
    """Backfill first-release history from ALFRED (no key) so historical runs see data as first published."""
    from .sources.fred import first_release
    store, reg = Store(), load_registry()
    for sid in args.ids.split(","):
        ind = reg[sid]
        vals, seen = first_release(ind.source_id, args.start, date.today().isoformat())
        n = store.write_history(sid, vals * ind.scale, seen)
        print(f"{sid:<12} {len(vals):>5} first releases, {n} new vintage rows", flush=True)
    return 0


def cmd_all(args) -> int:
    args.ids, args.force = None, False
    cmd_refresh(args)
    args.as_of, args.no_research = None, False
    cmd_build(args)
    return cmd_report(args)


def main(argv=None) -> int:
    warnings.filterwarnings("ignore", message=".*Sorting by default when concatenating.*")
    ap = argparse.ArgumentParser(prog="macro")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("refresh", help="fetch due series")
    r.add_argument("--ids")
    r.add_argument("--force", action="store_true", help="ignore refresh cadence")
    r.set_defaults(func=cmd_refresh)
    b = sub.add_parser("build", help="run the model and write site/snapshot.json")
    b.add_argument("--as-of", help="point-in-time run, YYYY-MM-DD (not saved to history)")
    b.add_argument("--no-research", action="store_true", help="skip lags/analogues/back-tests (faster)")
    b.set_defaults(func=cmd_build)
    v = sub.add_parser("vintages", help="backfill first-release history from ALFRED")
    v.add_argument("--ids", default="PAYEMS,UNRATE,INDPRO,PCEPILFE,CPILFESL,PCEC96,DSPIC96,RRSFS,M2SL,GDPC1")
    v.add_argument("--start", default="2000-01-31")
    v.set_defaults(func=cmd_vintages)
    rp = sub.add_parser("report", help="write the weekly report from site/snapshot.json")
    rp.set_defaults(func=cmd_report)
    a = sub.add_parser("all", help="refresh due data, build, write the report")
    a.set_defaults(func=cmd_all)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
