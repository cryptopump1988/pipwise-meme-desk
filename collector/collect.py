"""Live collector for Pipwise Meme Desk. Runs on GitHub Actions every ~10 minutes.

Reads public data only (no sign-in, no wallet, no trading):
  * Solana public RPC          - pump.fun graduations (Migrate transactions of pump.fun's migration account)
  * GeckoTerminal public API  - prices, liquidity, trades and token info (socials, description, holders)
  * CoinGecko simple price    - SOL/USD for the SOL regime features
Writes docs/data/live.json (dashboard) and docs/data/state.json (memory between runs).
Every BUY signal opens a PAPER position at the first price seen and closes it 60 min after graduation.
"""
import json, os, pickle, sys, time, math, re
from datetime import datetime, timezone
import requests
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "docs", "data")
STATE_F, LIVE_F = os.path.join(DATA, "state.json"), os.path.join(DATA, "live.json")
GT = "https://api.geckoterminal.com/api/v2"
PUMP = "https://frontend-api-v3.pump.fun"
HDR = {"Accept": "application/json;version=20230302", "User-Agent": "pipwise-meme-desk/1.0 (paper research)"}
NOW = int(time.time())
PAPER_START, PAPER_SIZE, COST = 10_000.0, 100.0, 0.03
HOLD_SEC, MAX_ENTRY_DELAY = 3600, 15 * 60

M = pickle.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "model.pkl"), "rb"))
FEATS, THR, WATCH = M["features"], M["threshold"], M["watch_threshold"]
log = []

def get(url, params=None, tries=3):
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=HDR, timeout=20)
            if r.status_code == 429:
                log.append(f"429 {url[:70]}"); time.sleep(25); continue
            if r.ok:
                return r.json()
            log.append(f"{r.status_code} {url[:90]}")
            return None
        except Exception as e:  # network hiccup
            log.append(f"err {type(e).__name__} {url[:90]}")
            time.sleep(3)
    return None

def load_state():
    if os.path.exists(STATE_F):
        return json.load(open(STATE_F))
    return {"coins": {}, "sol": {}, "paper": {"cash": PAPER_START, "open": [], "closed": []}, "sym_seen": {}, "runs": 0}

# ---------------- sources ----------------
def sol_price(st):
    j = get("https://api.coingecko.com/api/v3/simple/price", {"ids": "solana", "vs_currencies": "usd"})
    p = (j or {}).get("solana", {}).get("usd")
    if p:
        st["sol"][str((NOW // 3600) * 3600)] = p
    if len(st["sol"]) < 26:  # backfill hourly history so the 6h/24h SOL features work from the first run
        h = get("https://api.coingecko.com/api/v3/coins/solana/market_chart", {"vs_currency": "usd", "days": 3})
        for ts, px in (h or {}).get("prices", []):
            k = str((int(ts / 1000) // 3600) * 3600)
            st["sol"].setdefault(k, px)
    # keep 3 days
    st["sol"] = {k: v for k, v in st["sol"].items() if int(k) > NOW - 3 * 86400}
    return p

GAP = 6.5  # seconds between GeckoTerminal calls (free tier allows ~10 per minute)
SCAN = {"pages": 0, "oldest": None, "stop_at": NOW - 3600, "sigs": 0, "src": "solana-rpc"}
RPC = "https://api.mainnet-beta.solana.com"
MIGRATOR = "39azUYFWPz3VHgKCf3VChUwbpURdCHRxjWVowf5jUJjg"  # pump.fun's migration account (signs every graduation)
WSOL = "So11111111111111111111111111111111111111112"

def rpc(method, params, tries=3):
    for i in range(tries):
        try:
            r = requests.post(RPC, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=25)
            if r.status_code == 429:
                log.append(f"429 rpc {method}"); time.sleep(8); continue
            j = r.json()
            if "result" in j:
                return j["result"]
            log.append(f"rpc {method} {str(j.get('error'))[:80]}")
        except Exception as e:
            log.append(f"err rpc {method} {type(e).__name__}")
        time.sleep(2)
    return None

def new_graduations(st):
    """Every pump.fun graduation: successful 'Migrate' transactions signed by pump.fun's migration account."""
    done = st.setdefault("grad_sigs", {})
    sigs = rpc("getSignaturesForAddress", [MIGRATOR, {"limit": 1000}]) or []
    SCAN["sigs"] = len(sigs)
    if sigs:
        SCAN["oldest"] = min(x.get("blockTime") or NOW for x in sigs)
    found = []
    for x in sigs:
        t = x.get("blockTime") or 0
        if x.get("err") is not None or t < SCAN["stop_at"] or x["signature"] in done:
            continue
        tx = rpc("getTransaction", [x["signature"], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 1}], tries=2)
        time.sleep(0.3)
        if not tx:
            continue  # try again next run
        done[x["signature"]] = t
        m = tx.get("meta") or {}
        if not any("Instruction: Migrate" in l for l in (m.get("logMessages") or [])):
            continue
        mints = {b["mint"] for b in m.get("postTokenBalances") or []} - {WSOL}
        mint = next((q for q in mints if q.endswith("pump")), next(iter(mints), None))
        if mint:
            found.append({"mint": mint, "mig_ts": t, "sig": x["signature"]})
    st["grad_sigs"] = {k: v for k, v in done.items() if v > NOW - 3 * 3600}
    SCAN["pages"] = len(found)
    return found

def token_market(mints):
    """Price, liquidity and 5-minute trades for each mint from GeckoTerminal (30 mints per call)."""
    out = {}
    for i in range(0, len(mints), 30):
        chunk = mints[i:i + 30]
        j = get(f"{GT}/networks/solana/tokens/multi/{','.join(chunk)}", {"include": "top_pools"})
        pools = {p["id"]: p for p in (j or {}).get("included", []) or [] if p.get("type") == "pool"}
        for tkn in (j or {}).get("data", []) or []:
            a = tkn.get("attributes", {})
            tp = ((tkn.get("relationships", {}).get("top_pools") or {}).get("data") or [])
            cand = [pools[q["id"]] for q in tp if q["id"] in pools]
            # after graduation the bonding-curve pool is empty: use the deepest pool (the PumpSwap one)
            best = max(cand, key=lambda q: float(q.get("attributes", {}).get("reserve_in_usd") or 0), default={})
            pa = best.get("attributes", {})
            is_base = ((best.get("relationships", {}).get("base_token") or {}).get("data") or {}).get("id", "") == "solana_" + a.get("address", "")
            ppx = pa.get("base_token_price_usd") if is_base else pa.get("quote_token_price_usd")
            out[a.get("address")] = {"price": float(ppx or a.get("price_usd") or 0), "name": a.get("name") or "", "symbol": a.get("symbol") or "",
                                     "pool": pa.get("address"), "liq": float(pa.get("reserve_in_usd") or a.get("total_reserve_in_usd") or 0),
                                     "fdv": float(a.get("fdv_usd") or 0), "tx5": (pa.get("transactions") or {}).get("m5", {}),
                                     "vol5": float((pa.get("volume_usd") or {}).get("m5") or 0),
                                     "pool_dex": ((best.get("relationships", {}).get("dex") or {}).get("data") or {}).get("id")}
        time.sleep(GAP)
    return out

def pump_meta(mint):
    j = get(f"{PUMP}/coins/{mint}", tries=1)
    if isinstance(j, dict) and j.get("mint"):
        return {"name": j.get("name"), "symbol": j.get("symbol"), "description": j.get("description") or "",
                "twitter": j.get("twitter") or "", "telegram": j.get("telegram") or "", "website": j.get("website") or "",
                "src": "pump.fun"}
    return None

def gt_info(mint):
    j = get(f"{GT}/networks/solana/tokens/{mint}/info")
    a = ((j or {}).get("data") or {}).get("attributes")
    if not a:
        return None
    tw = a.get("twitter_handle") or ""
    tg = a.get("telegram_handle") or ""
    hold = a.get("holders") or {}
    dist = hold.get("distribution_percentage") or {}
    return {"name": a.get("name"), "symbol": a.get("symbol"), "description": a.get("description") or "",
            "twitter": f"https://x.com/{tw}" if tw else "", "telegram": f"https://t.me/{tg}" if tg else "",
            "website": (a.get("websites") or [""])[0] if a.get("websites") else "",
            "holders": hold.get("count"), "top10": dist.get("top_10"), "gt_score": a.get("gt_score"),
            "mint_auth": a.get("mint_authority"), "freeze_auth": a.get("freeze_authority"), "src": "geckoterminal"}

def pool_prices(pools):
    out = {}
    for i in range(0, len(pools), 30):
        chunk = [p for p in pools[i:i + 30] if p]
        if not chunk:
            continue
        j = get(f"{GT}/networks/solana/pools/multi/{','.join(chunk)}")
        for p in (j or {}).get("data", []) or []:
            a = p.get("attributes", {})
            try:
                out[a["address"]] = float(a.get("base_token_price_usd") or 0)
            except Exception:
                pass
        time.sleep(GAP)
    return out

# ---------------- features (same definitions as research/build_dataset.py) ----------------
def features(c, st):
    m = c.get("meta") or {}
    tw = m.get("twitter") or ""
    is_status = int("/status/" in tw)
    is_profile = int(bool(tw) and not is_status and re.search(r"(x\.com|twitter\.com)/[A-Za-z0-9_]+/?$", tw) is not None)
    has_tw, has_web = int(bool(tw)), int(bool(m.get("website")))
    has_tg = int("t.me" in (m.get("telegram") or ""))
    sym = (m.get("symbol") or "").upper().strip()
    t = c["mig_ts"]
    hr = (t // 3600) * 3600
    sol = {int(k): v for k, v in st["sol"].items()}
    s_now, s6, s24 = sol.get(hr - 3600), sol.get(hr - 7 * 3600), sol.get(hr - 25 * 3600)
    grads = [x for x in st["coins"].values() if t - 3600 <= x["mig_ts"] < t]
    known = [x for x in st["coins"].values() if t - 7 * 3600 <= x["mig_ts"] <= t - 3600 and x.get("ret1h") is not None]
    dt = datetime.fromtimestamp(t, tz=timezone.utc)
    return {"has_meta": int(bool(m)), "has_twitter": has_tw, "tw_is_status": is_status, "tw_is_profile": is_profile,
            "has_website": has_web, "has_telegram": has_tg, "n_socials": has_tw + has_web + has_tg,
            "desc_len": len(m.get("description") or ""), "name_len": len(m.get("name") or ""),
            "sym_prior": st["sym_seen"].get(sym, 0) if sym else 0,
            "sol_chg_24h": (s_now / s24 - 1) if s_now and s24 else np.nan,
            "sol_chg_6h": (s_now / s6 - 1) if s_now and s6 else np.nan,
            "hour_utc": dt.hour, "weekday": dt.weekday(),
            "reg_n_6h": len(known) if known else np.nan,
            "reg_wr_6h": (sum(1 for x in known if x["ret1h"] > 0) / len(known)) if known else np.nan,
            "grads_last_1h": len(grads)}

def checks(c):
    m = c.get("meta") or {}
    g = c.get("gt") or {}
    out = []
    def add(name, ok, val):
        out.append({"name": name, "ok": ok, "val": val})
    add("Mint authority revoked", None if g.get("mint_auth") is None else g.get("mint_auth") in ("no", False, None, ""), g.get("mint_auth"))
    add("Freeze authority revoked", None if g.get("freeze_auth") is None else g.get("freeze_auth") in ("no", False, None, ""), g.get("freeze_auth"))
    top10 = g.get("top10")
    try:
        top10 = float(top10)
    except Exception:
        top10 = None
    add("Top-10 holders under 35%", None if top10 is None else top10 < 35, top10)
    add("Liquidity above $15k", c.get("liq", 0) >= 15000, round(c.get("liq", 0)))
    tx = c.get("tx5") or {}
    b, s = tx.get("buyers") or tx.get("buys") or 0, tx.get("sellers") or tx.get("sells") or 0
    add("More buyers than sellers (5m)", (b > s) if (b or s) else None, f"{b}/{s}")
    add("Has socials", bool(m.get("twitter") or m.get("telegram") or m.get("website")), None)
    return out

# ---------------- main ----------------
def run(probe=False):
    os.makedirs(DATA, exist_ok=True)
    st = load_state()
    st["runs"] += 1
    sol = sol_price(st)
    SCAN["stop_at"] = NOW - 3600 if "grad_sigs" not in st else min(st.get("last_scan", NOW - 3600), NOW - 600) - 300
    grads = new_graduations(st)
    fresh = [c["mint"] for c in st["coins"].values() if NOW - c["mig_ts"] <= HOLD_SEC + 900]
    mk = token_market(list(dict.fromkeys([g["mint"] for g in grads] + fresh)))
    for g in grads:
        g.update({"price": 0.0, "name": "", "pool": None, "liq": 0.0, "fdv": 0.0, "tx5": {}, "vol5": 0.0, "dex": "pumpswap"})
        g.update(mk.get(g["mint"]) or {})
    st["last_scan"] = NOW
    if probe:
        sample = {"new_pools_first": grads[:3], "n": len(grads)}
        if grads:
            sample["pump_meta"] = pump_meta(grads[0]["mint"])
            sample["gt_info"] = gt_info(grads[0]["mint"])
        sample["sol"] = sol
        sample["log"] = log
        json.dump(sample, open(os.path.join(DATA, "probe.json"), "w"), indent=1, default=str)
        print(json.dumps(sample, indent=1, default=str)[:4000])
        return

    # 1) register new graduations
    budget = 8  # metadata look-ups per run (GeckoTerminal free tier is ~30 calls/min), newest coins first
    meta_for = {g["mint"] for g in sorted(grads, key=lambda x: -x["mig_ts"])[:budget]}
    for g in sorted(grads, key=lambda x: x["mig_ts"]):
        c = st["coins"].get(g["mint"])
        if c:
            c.update({k: g[k] for k in ("liq", "fdv", "tx5", "vol5")})
            continue
        c = dict(g, first_seen=NOW, entry_price=g["price"], path=[[NOW, g["price"]]])
        c["meta"] = None
        if g["mint"] in meta_for:
            c["gt"] = gt_info(g["mint"]) or {}
            if c["gt"]:
                c["meta"] = {k: c["gt"].get(k) for k in ("name", "symbol", "description", "twitter", "telegram", "website")}
            time.sleep(GAP)
        f = features(c, st)
        X = pd.DataFrame([f])[FEATS]
        c["feat"] = {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in f.items()}
        c["score"] = float(M["model"].predict_proba(X)[:, 1][0])
        delay = NOW - c["mig_ts"]
        c["signal"] = ("BUY" if c["entry_price"] > 0 else "PENDING") if (c["score"] >= THR and delay <= MAX_ENTRY_DELAY) else ("WATCH" if c["score"] >= WATCH else "SKIP")
        c["checks"] = checks(c)
        sym = ((c.get("meta") or {}).get("symbol") or "").upper().strip()
        if sym:
            st["sym_seen"][sym] = st["sym_seen"].get(sym, 0) + 1
        st["coins"][g["mint"]] = c
        if c["signal"] == "BUY":
            st["paper"]["open"].append({"mint": g["mint"], "sym": sym or c["name"], "entry": c["entry_price"], "t_in": NOW,
                                        "mig_ts": c["mig_ts"], "score": c["score"], "size": PAPER_SIZE})
            st["paper"]["cash"] -= PAPER_SIZE

    # 2) update prices of everything younger than 75 min, settle 1h outcomes and paper trades
    live = [c for c in st["coins"].values() if NOW - c["mig_ts"] <= HOLD_SEC + 900]
    for c in live:
        q = mk.get(c["mint"]) or {}
        p = q.get("price")
        if q:
            c.update({k: q[k] for k in ("liq", "fdv", "tx5", "vol5") if k in q})
            if q.get("pool"):
                c["pool"] = q["pool"]
        if c.get("signal") == "PENDING" and NOW - c["mig_ts"] > MAX_ENTRY_DELAY:
            c["signal"] = "WATCH"  # no price inside the entry window: no paper trade
        if c.get("signal") == "PENDING":  # model said BUY but there was no price yet
            if p:
                c.update({"signal": "BUY", "entry_price": p, "path": [[NOW, p]]})
                sym = ((c.get("meta") or {}).get("symbol") or c.get("name") or "").upper()
                st["paper"]["open"].append({"mint": c["mint"], "sym": sym, "entry": p, "t_in": NOW, "mig_ts": c["mig_ts"], "score": c["score"], "size": PAPER_SIZE})
                st["paper"]["cash"] -= PAPER_SIZE
            continue
        if c.get("entry_price", 0) <= 0 and p:
            c["entry_price"] = p  # first price seen (used only for the 1-hour outcome)
        if p:
            c["path"].append([NOW, p]); c["last_price"] = p
            if c.get("ret1h") is None and NOW - c["mig_ts"] >= HOLD_SEC and c["entry_price"] > 0:
                c["ret1h"] = p / c["entry_price"] - 1
    still = []
    for pos in st["paper"]["open"]:
        c = st["coins"].get(pos["mint"], {})
        if NOW - pos["mig_ts"] >= HOLD_SEC and c.get("last_price"):
            ret = c["last_price"] / pos["entry"] - 1 - COST
            path = [q for _, q in c.get("path", [])] or [pos["entry"]]
            pos.update({"exit": c["last_price"], "t_out": NOW, "ret": ret, "pnl": pos["size"] * ret,
                        "max_ret": max(path) / pos["entry"] - 1, "min_ret": min(path) / pos["entry"] - 1})
            st["paper"]["cash"] += pos["size"] * (1 + ret)
            st["paper"]["closed"].append(pos)
        elif NOW - pos["mig_ts"] > HOLD_SEC + 4 * 3600:  # no price for 4h after expiry: treat as dead (-100%)
            pos.update({"exit": 0, "t_out": NOW, "ret": -1.0, "pnl": -pos["size"], "max_ret": None, "min_ret": -1})
            st["paper"]["closed"].append(pos)
        else:
            still.append(pos)
    st["paper"]["open"] = still

    # 3) prune memory (keep 8h of coins, last 3000 paper trades)
    st["coins"] = {k: v for k, v in st["coins"].items() if v["mig_ts"] > NOW - 8 * 3600}
    for c in st["coins"].values():
        c["path"] = c["path"][-20:]
    st["paper"]["closed"] = st["paper"]["closed"][-3000:]
    json.dump(st, open(STATE_F, "w"), default=float)
    write_live(st, sol)

def write_live(st, sol):
    closed = st["paper"]["closed"]
    wins = [p for p in closed if p["ret"] > 0]
    equity = PAPER_START + sum(p["pnl"] for p in closed)
    coins = sorted(st["coins"].values(), key=lambda c: -c["mig_ts"])
    rows = []
    for c in coins[:80]:
        m = c.get("meta") or {}
        rows.append({"mint": c["mint"], "sym": (m.get("symbol") or c.get("name", "")[:10]), "name": m.get("name") or c.get("name"),
                     "mig_ts": c["mig_ts"], "age_min": round((NOW - c["mig_ts"]) / 60), "score": round(c.get("score", 0), 4),
                     "signal": c.get("signal"), "entry": c.get("entry_price"), "last": c.get("last_price"),
                     "chg": (c["last_price"] / c["entry_price"] - 1) if c.get("last_price") and c.get("entry_price") else None,
                     "liq": c.get("liq"), "fdv": c.get("fdv"), "checks": c.get("checks"), "feat": c.get("feat"),
                     "path": c.get("path", [])[-12:]})
    hist = np.histogram([p["ret"] for p in closed[-500:]], bins=20, range=(-1, 2))[0].tolist() if closed else []
    live = {"updated": NOW, "sol": sol, "sol_hist": [st["sol"][k] for k in sorted(st["sol"], key=int)][-72:], "threshold": THR, "watch_threshold": WATCH, "runs": st["runs"],
            "grads_last_1h": sum(1 for c in st["coins"].values() if NOW - c["mig_ts"] <= 3600),
            "paper": {"start": PAPER_START, "equity": equity, "cash": st["paper"]["cash"], "trades": len(closed),
                      "win_rate": (len(wins) / len(closed)) if closed else None,
                      "avg_win": float(np.mean([p["ret"] for p in wins])) if wins else None,
                      "avg_loss": float(np.mean([p["ret"] for p in closed if p["ret"] <= 0])) if len(wins) < len(closed) else None,
                      "open": st["paper"]["open"], "recent": closed[-25:][::-1], "hist": hist,
                      "curve": np.cumsum([p["pnl"] for p in closed[-300:]]).round(2).tolist() if closed else []},
            "coins": rows, "log": log[-20:],
            "scan": {"pages": SCAN["pages"], "window_min": round((NOW - SCAN["oldest"]) / 60, 1) if SCAN["oldest"] else None,
                     "gap_ok": bool(SCAN["oldest"] and SCAN["oldest"] <= SCAN["stop_at"])}}
    json.dump(live, open(LIVE_F, "w"), default=float)
    print(f"run {st['runs']}: grads seen {len(st['coins'])}, open {len(st['paper']['open'])}, closed {len(closed)}, log {log[-5:]}")

if __name__ == "__main__":
    run(probe="--probe" in sys.argv)
