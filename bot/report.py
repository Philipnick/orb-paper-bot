"""Builds journal/REPORT.md from journal/fills.csv and journal/daily.csv."""
import csv
from collections import defaultdict
from datetime import datetime, timezone


def _read(path):
    if not path.exists():
        return []
    with path.open() as f:
        return list(csv.DictReader(f))


def round_trips(fills):
    """Group fills by (date, symbol): one day trade each. P&L only when bought qty == sold qty."""
    g = defaultdict(lambda: {"bq": 0.0, "bc": 0.0, "sq": 0.0, "sp": 0.0})
    for f in fills:
        k = (f["date"], f["symbol"])
        q, p = float(f["qty"]), float(f["price"])
        if f["side"] == "buy":
            g[k]["bq"] += q
            g[k]["bc"] += q * p
        else:
            g[k]["sq"] += q
            g[k]["sp"] += q * p
    out = []
    for (d, s), v in sorted(g.items()):
        if v["bq"] and abs(v["bq"] - v["sq"]) < 1e-9:
            out.append({"date": d, "symbol": s, "qty": v["bq"], "entry": v["bc"] / v["bq"],
                        "exit": v["sp"] / v["sq"], "pnl": v["sp"] - v["bc"]})
    return out


def _is_long(s):
    return (s.get("side") or "long") == "long"


def filter_section(signals):
    scored = [s for s in signals if s.get("outcome") and s.get("r") and _is_long(s)
              and s.get("decision") != "scartato_limite"]
    if not scored:
        return []
    def line(name, group):
        if not group:
            return f"| {name} | 0 | – | – | – |"
        rs = [float(s["r"]) for s in group]
        tgt = sum(1 for s in group if s["outcome"] == "target")
        stp = sum(1 for s in group if s["outcome"] == "stop")
        return f"| {name} | {len(group)} | {tgt} | {stp} | {sum(rs) / len(rs):+.2f} R |"
    taken = [s for s in scored if s["decision"] == "entrato"]
    skipped = [s for s in scored if s["decision"] == "scartato_tm"]
    return ["## Filtro Time Machine: serve davvero?", "",
            "Esito teorico di ogni breakout (stesse regole di stop/obiettivo), presi o scartati dal filtro.", "",
            "| Gruppo | Segnali | Obiettivo | Stop | Media |", "|---|---:|---:|---:|---:|",
            line("Presi (il filtro ha detto sì)", taken),
            line("Scartati dal filtro", skipped),
            line("Tutti i breakout", scored), "",
            "Se i *presi* fanno meglio degli *scartati*, il filtro funziona. Se no, sta solo riducendo le operazioni.", ""]


def _avg(vals):
    vals = [float(v) for v in vals if v not in ("", None)]
    return (sum(vals) / len(vals), len(vals)) if vals else (None, 0)


def variants_section(signals):
    """What-if table from signals.csv: farther targets, shorts, market and volume filters (theory only)."""
    rows = [s for s in signals if s.get("r") not in ("", None)]
    newer = [s for s in rows if s.get("r_15") not in ("", None)]  # rows scored with the extra columns
    if not newer:
        return []
    longs = [s for s in newer if _is_long(s) and s.get("decision") != "scartato_limite"]
    taken = [s for s in longs if s.get("decision") == "entrato"]
    shorts = [s for s in newer if not _is_long(s)]

    def cell(group, col):
        m, n = _avg(s.get(col) for s in group)
        return f"{m:+.2f} R" if n else "–"

    L = ["## Varianti in teoria", "",
         f"Calcolate solo sui segnali registrati con le colonne nuove ({len(newer)}). Nessuna di queste è stata tradata.", "",
         "| Gruppo | Segnali | Obiettivo 1R | 1,5R | 2R |", "|---|---:|---:|---:|---:|"]
    groups = [("Long, tutti i breakout", longs), ("Long, presi dal filtro", taken), ("Short (rottura sotto il minimo)", shorts),
              ("Long con SPY sopra il suo range", [s for s in longs if str(s.get("spy_ok")) == "1"]),
              ("Long con SPY sotto il suo range", [s for s in longs if str(s.get("spy_ok")) == "0"]),
              ("Long con volume relativo ≥ 1,5", [s for s in longs if s.get("rvol") not in ("", None) and float(s["rvol"]) >= 1.5]),
              ("Long con volume relativo < 1,5", [s for s in longs if s.get("rvol") not in ("", None) and float(s["rvol"]) < 1.5])]
    for name, g in groups:
        if g:
            L.append(f"| {name} | {len(g)} | {cell(g, 'r')} | {cell(g, 'r_15')} | {cell(g, 'r_20')} |")
    L += ["", "Media in multipli di R (rischio = distanza fra ingresso e stop). Con poche decine di segnali "
          "le differenze sono quasi sempre rumore.", ""]
    return L


def build(fills, daily, signals=()):
    trips = round_trips(fills)
    wins = [t for t in trips if t["pnl"] > 0]
    losses = [t for t in trips if t["pnl"] <= 0]
    gross_w = sum(t["pnl"] for t in wins)
    gross_l = -sum(t["pnl"] for t in losses)
    L = ["# Report del bot ORB (conto demo Alpaca)", "",
         f"_Aggiornato: {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC_", ""]
    if daily:
        start = float(daily[0]["prev_equity"])
        end = float(daily[-1]["equity"])
        ret = (end / start - 1) * 100
        L += ["## Conto", "",
              f"- Giorni di borsa registrati: **{len(daily)}** (dal {daily[0]['date']} al {daily[-1]['date']})",
              f"- Capitale: {start:,.2f} $ → **{end:,.2f} $** (**{ret:+.2f}%**)"]
        spys = [d for d in daily if d.get("spy")]
        if len(spys) >= 2:
            sret = (float(spys[-1]["spy"]) / float(spys[0]["spy"]) - 1) * 100
            L.append(f"- S&P 500 (SPY) nello stesso periodo, dal primo all'ultimo giorno registrato: {sret:+.2f}%")
        L.append("")
    L += ["## Operazioni", ""]
    if not trips:
        L.append("Nessuna operazione completata finora.")
    else:
        n = len(trips)
        L += [f"- Operazioni: **{n}** · vinte {len(wins)} · perse {len(losses)} · "
              f"percentuale vincenti **{len(wins) / n * 100:.0f}%**",
              f"- P&L totale: **{sum(t['pnl'] for t in trips):+,.2f} $**",
              f"- Vincita media: {gross_w / len(wins):+,.2f} $" if wins else "- Vincita media: n/d",
              f"- Perdita media: {-gross_l / len(losses):+,.2f} $" if losses else "- Perdita media: n/d",
              f"- Profit factor: {gross_w / gross_l:.2f}" if gross_l else "- Profit factor: n/d",
              "", "| Data | Titolo | Qtà | Entrata | Uscita | P&L $ |", "|---|---|---:|---:|---:|---:|"]
        for t in reversed(trips[-50:]):
            L.append(f"| {t['date']} | {t['symbol']} | {t['qty']:g} | {t['entry']:.2f} | {t['exit']:.2f} | {t['pnl']:+.2f} |")
    L += [""] + filter_section(list(signals)) + variants_section(list(signals))
    L += ["## Giorni", "", "| Data | Capitale $ | P&L $ | Esecuzioni |", "|---|---:|---:|---:|"]
    for d in reversed(daily[-60:]):
        L.append(f"| {d['date']} | {float(d['equity']):,.2f} | {float(d['pnl']):+,.2f} | {d['fills']} |")
    L += ["", "_Simulazione su conto paper. Non è un consiglio finanziario._", ""]
    return "\n".join(L)


def write(journal_dir):
    journal_dir.mkdir(parents=True, exist_ok=True)
    md = build(_read(journal_dir / "fills.csv"), _read(journal_dir / "daily.csv"),
               _read(journal_dir / "signals.csv"))
    (journal_dir / "REPORT.md").write_text(md)
