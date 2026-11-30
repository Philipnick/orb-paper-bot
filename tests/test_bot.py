import json
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from bot.strategy import NY, find_signal, parse_bars, plan_trade
from bot.report import build, round_trips

CFG = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text())
DAY = date(2026, 10, 19)


def mk(prices):
    """prices: list of (o,h,l,c) for consecutive 5-min bars from 9:30 NY."""
    out = []
    t0 = datetime(2026, 10, 19, 9, 30, tzinfo=NY)
    for i, (o, h, l, c) in enumerate(prices):
        t = (t0 + timedelta(minutes=5 * i)).astimezone(tz=None)
        out.append({"t": (t0 + timedelta(minutes=5 * i)).isoformat(), "o": o, "h": h, "l": l, "c": c, "v": 1000})
    return parse_bars(out)


RANGE = [(100, 101, 99.5, 100.5), (100.5, 100.8, 99.8, 100.2), (100.2, 100.9, 99.9, 100.6)]  # hi 101, lo 99.5


def at(h, m):
    return datetime(2026, 10, 19, h, m, 5, tzinfo=NY)


class Strategy(unittest.TestCase):
    def test_breakout_fresh(self):
        bars = mk(RANGE + [(100.6, 101.4, 100.5, 101.3)])  # 9:45 bar closes above 101
        sig = find_signal(bars, DAY, at(9, 50), CFG)
        self.assertIsNotNone(sig)
        self.assertAlmostEqual(sig["or_mid"], 100.25)

    def test_bar_not_complete(self):
        bars = mk(RANGE + [(100.6, 101.4, 100.5, 101.3)])
        self.assertIsNone(find_signal(bars, DAY, at(9, 48), CFG))

    def test_stale_breakout_ignored(self):
        bars = mk(RANGE + [(100.6, 101.4, 100.5, 101.3), (101.3, 101.6, 101.1, 101.5)])
        self.assertIsNone(find_signal(bars, DAY, at(9, 55), CFG))

    def test_no_breakout(self):
        bars = mk(RANGE + [(100.6, 101.2, 100.5, 100.9)])
        self.assertIsNone(find_signal(bars, DAY, at(9, 50), CFG))

    def test_incomplete_range(self):
        self.assertIsNone(find_signal(mk(RANGE[:2]), DAY, at(9, 50), CFG))

    def test_plan(self):
        bars = mk(RANGE + [(100.6, 101.4, 100.5, 101.3)])
        sig = find_signal(bars, DAY, at(9, 50), CFG)
        p = plan_trade(sig, 100000, 200000, CFG)
        self.assertEqual(p["stop"], 100.25)
        self.assertAlmostEqual(p["target"], 102.35, places=2)
        # risk 0.5% of 100k = 500 / 1.05 = 476, cap 50% = 50000/101.3 = 493 -> the risk decides
        self.assertEqual(p["qty"], 476)
        self.assertLessEqual(p["max_loss"], 500)


class Report(unittest.TestCase):
    def test_round_trips_and_build(self):
        fills = [
            {"date": "2026-10-19", "symbol": "TSLA", "side": "buy", "qty": "8", "price": "364.18"},
            {"date": "2026-10-19", "symbol": "TSLA", "side": "sell", "qty": "8", "price": "370.04"},
            {"date": "2026-10-19", "symbol": "AMD", "side": "buy", "qty": "10", "price": "100"},
            {"date": "2026-10-19", "symbol": "AMD", "side": "sell", "qty": "10", "price": "99"},
        ]
        trips = round_trips(fills)
        self.assertEqual(len(trips), 2)
        self.assertAlmostEqual(sum(t["pnl"] for t in trips), 8 * 5.86 - 10, places=6)
        daily = [{"date": "2026-10-19", "equity": "100036.88", "prev_equity": "100000", "pnl": "36.88",
                  "fills": "4", "spy": "600"}]
        md = build(fills, daily)
        self.assertIn("percentuale vincenti **50%**", md)


from bot import timemachine as tmm
from bot.strategy import Bar


def session(d, closes_after_range, base=100.0):
    """A synthetic session: range 99.5-101 then bars that move by the given closes."""
    t0 = datetime(d.year, d.month, d.day, 9, 30, tzinfo=NY)
    bars = [Bar(t0, 100, 101, 99.5, 100.5), Bar(t0 + timedelta(minutes=5), 100.5, 100.8, 99.8, 100.2),
            Bar(t0 + timedelta(minutes=10), 100.2, 100.9, 99.9, 100.6)]
    p = 100.6
    for i, c in enumerate(closes_after_range):
        t = t0 + timedelta(minutes=15 + 5 * i)
        bars.append(Bar(t, p, max(p, c) + 0.05, min(p, c) - 0.05, c))
        p = c
    return bars


class TimeMachine(unittest.TestCase):
    def test_first_hit(self):
        b = session(DAY, [101.3, 102.0, 102.5])
        self.assertEqual(tmm.first_hit(b[4:], 100.25, 102.35)[0], "target")
        self.assertEqual(tmm.first_hit(b[4:], 101.28, 110)[0], "stop")
        self.assertEqual(tmm.first_hit(b[4:5], 99, 110)[0], "flat")

    def test_uptrend_history_passes(self):
        hist = []
        for k in range(1, 30):
            d = DAY - timedelta(days=k)
            hist += session(d, [101.3 + 0.3 * i for i in range(70)])
        entry_time = datetime(2026, 10, 19, 9, 50, tzinfo=NY)
        flat = datetime(2026, 10, 19, 15, 50, tzinfo=NY)
        cfg = dict(CFG, tm_simulations=500)
        v = tmm.evaluate(hist, DAY, entry_time, 101.3, 100.25, 102.35, cfg, flat, seed=1)
        self.assertGreater(v["p_target"], 0.9)
        self.assertTrue(v["pass"])
        self.assertEqual(v["hist_fired"], 29)
        self.assertEqual(v["hist_target"], 29)

    def test_downtrend_history_fails(self):
        hist = []
        for k in range(1, 30):
            d = DAY - timedelta(days=k)
            hist += session(d, [101.3] + [101.0 - 0.3 * i for i in range(69)])
        entry_time = datetime(2026, 10, 19, 9, 50, tzinfo=NY)
        flat = datetime(2026, 10, 19, 15, 50, tzinfo=NY)
        v = tmm.evaluate(hist, DAY, entry_time, 101.3, 100.25, 102.35, dict(CFG, tm_simulations=500), flat, seed=1)
        self.assertFalse(v["pass"])
        self.assertGreater(v["hist_stop"], 0)

    def test_report_filter_section(self):
        sig = [{"decision": "entrato", "outcome": "target", "r": "1.00"},
               {"decision": "scartato_tm", "outcome": "stop", "r": "-1.00"}]
        md = build([], [], sig)
        self.assertIn("Scartati dal filtro | 1 | 0 | 1 | -1.00 R", md)


# ---------------------------------------------------------------- additions (Nov 2026)
import csv
import tempfile
from unittest import mock

from bot import main as botmain
from bot.report import variants_section
from bot.strategy import levels, market_ok


class Short(unittest.TestCase):
    def test_short_breakdown(self):
        bars = mk(RANGE + [(100.0, 100.1, 99.1, 99.2)])  # 9:45 bar closes below 99.5
        sig = find_signal(bars, DAY, at(9, 50), CFG, side="short")
        self.assertIsNotNone(sig)
        self.assertIsNone(find_signal(bars, DAY, at(9, 50), CFG))  # no long signal
        stop, target = levels(sig["close"], sig["or_mid"], "short", 1.0)
        self.assertEqual(stop, 100.25)
        self.assertAlmostEqual(target, 98.15, places=2)

    def test_levels_long_matches_plan(self):
        bars = mk(RANGE + [(100.6, 101.4, 100.5, 101.3)])
        sig = find_signal(bars, DAY, at(9, 50), CFG)
        p = plan_trade(sig, 100000, 200000, CFG)
        self.assertEqual(levels(sig["close"], sig["or_mid"], "long", CFG["target_r"]), (p["stop"], p["target"]))

    def test_first_hit_short(self):
        b = session(DAY, [99.0, 98.5, 98.0])
        self.assertEqual(tmm.first_hit_side(b[4:], 100.25, 98.15, "short")[0], "target")
        self.assertEqual(tmm.first_hit_side(b[4:], 98.9, 90, "short")[0], "stop")

    def test_market_ok(self):
        up = mk(RANGE + [(100.6, 101.4, 100.5, 101.3)])
        down = mk(RANGE + [(100.6, 100.7, 100.0, 100.1)])
        self.assertTrue(market_ok(up, DAY, at(9, 50), CFG))
        self.assertFalse(market_ok(down, DAY, at(9, 50), CFG))
        self.assertIsNone(market_ok(up[:2], DAY, at(9, 50), CFG))

    def test_relative_volume(self):
        hist = []
        for k in range(1, 6):
            for b in session(DAY - timedelta(days=k), [101.3, 101.5]):
                b.v = 1000.0
                hist.append(b)
        slot = datetime(2026, 10, 19, 9, 45, tzinfo=NY)
        self.assertEqual(tmm.relative_volume(hist, DAY, slot, 2500.0, 5), 2.5)

    def test_variants_section(self):
        sig = [{"decision": "entrato", "side": "long", "outcome": "target", "r": "1.00", "r_15": "1.50", "r_20": "-1.00", "spy_ok": "1"},
               {"decision": "scartato_tm", "side": "long", "outcome": "stop", "r": "-1.00", "r_15": "-1.00", "r_20": "-1.00", "spy_ok": "0"},
               {"decision": "teorico_short", "side": "short", "outcome": "target", "r": "1.00", "r_15": "1.50", "r_20": "2.00"}]
        md = "\n".join(variants_section(sig))
        self.assertIn("| Long, tutti i breakout | 2 | +0.00 R | +0.25 R | -1.00 R |", md)
        self.assertIn("| Short (rottura sotto il minimo) | 1 | +1.00 R | +1.50 R | +2.00 R |", md)
        # old filter table must not count shorts
        self.assertIn("Tutti i breakout | 2 |", build([], [], sig))


def _raw(bars):
    return [{"t": b.start.isoformat(), "o": b.o, "h": b.h, "l": b.l, "c": b.c, "v": b.v} for b in bars]


class FakeApi:
    """Just enough of Alpaca for one morning + the evening scoring, offline."""
    def __init__(self):
        up = session(DAY, [101.3 + 0.3 * i for i in range(70)])            # breakout up, then keeps rising
        down = session(DAY, [99.2 - 0.3 * i for i in range(70)])           # breakdown, then keeps falling
        self.today = {"AAA": up, "BBB": down, "SPY": session(DAY, [101.3] * 70)}
        self.hist = [b for k in range(1, 30) for b in session(DAY - timedelta(days=k), [101.3 + 0.3 * i for i in range(70)])]
        self.submitted = []

    def calendar(self, day):
        return [{"date": day, "open": "09:30", "close": "16:00"}]

    def positions(self):
        return []

    def account(self):
        return {"equity": "100000", "last_equity": "100000", "buying_power": "200000"}

    def orders(self, **kw):
        return self.submitted

    def bars(self, symbols, tf, start, end=None):
        if end:  # history request of the Time Machine
            return {s: _raw(self.hist) for s in symbols}
        return {s: _raw(self.today[s]) for s in symbols if s in self.today}

    def latest_price(self, s):
        return 101.3

    def submit_order(self, body):
        self.submitted.append({"symbol": body["symbol"], "side": "buy", "client_order_id": body["client_order_id"],
                               "status": "accepted"})
        return {"status": "accepted"}


class EndToEnd(unittest.TestCase):
    def test_morning_and_scoring(self):
        api = FakeApi()
        cfg = dict(CFG, universe=["AAA", "BBB"], tm_simulations=300)
        clock = [datetime(2026, 10, 19, 9, 40, tzinfo=NY)]

        def fake_sleep(secs):
            clock[0] += timedelta(seconds=secs)

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(botmain, "JOURNAL", Path(tmp)), \
                mock.patch.object(botmain, "now_ny", lambda: clock[0]), \
                mock.patch.object(botmain.time, "sleep", fake_sleep), \
                mock.patch.object(botmain, "log", lambda m: None):
            botmain.cmd_morning(api, cfg)
            self.assertEqual([o["symbol"] for o in api.submitted], ["AAA"])
            open_dt = datetime(2026, 10, 19, 9, 30, tzinfo=NY)
            botmain.score_signals(api, open_dt, open_dt.replace(hour=16, minute=0), cfg)
            with (Path(tmp) / "signals.csv").open() as f:
                rows = {r["symbol"]: r for r in csv.DictReader(f)}
        a, b = rows["AAA"], rows["BBB"]
        self.assertEqual((a["decision"], a["side"], a["spy_ok"]), ("entrato", "long", "1"))
        self.assertEqual((a["outcome"], a["r"], a["r_15"], a["r_20"]), ("target", "1.00", "1.50", "2.00"))
        self.assertEqual((b["decision"], b["side"]), ("teorico_short", "short"))
        self.assertEqual((b["outcome"], b["r"], b["r_20"]), ("target", "1.00", "2.00"))


if __name__ == "__main__":
    unittest.main()
