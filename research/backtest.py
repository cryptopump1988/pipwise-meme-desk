"""Walk-forward backtest of entry filters for graduated pump.fun coins.

Trade: buy at the migration (graduation) price, sell inside the first hour, using the
MELT dataset's recorded 1-hour return. Round-trip cost 3% (fees + slippage).
Optional stop-loss: only checkable in the first 20 minutes (that is all the data holds).
Train = first 70% of coins by migration time, test = last 30% (never seen while choosing rules).
"""
import itertools, json, os
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

HERE = os.path.dirname(os.path.abspath(__file__))
d = pd.read_csv(f"{HERE}/coins_features.csv").sort_values("mig_ts").reset_index(drop=True)
COST = 0.03
d["net"] = d["ret"] - COST
d["win"] = (d["net"] > 0).astype(int)
split = int(len(d) * 0.70)
tr, te = d.iloc[:split].copy(), d.iloc[split:].copy()
fmt = lambda ts: pd.to_datetime(ts, unit="s", utc=True).strftime("%Y-%m-%d")
print(f"train {fmt(tr.mig_ts.min())}..{fmt(tr.mig_ts.max())} n={len(tr)} | test {fmt(te.mig_ts.min())}..{fmt(te.mig_ts.max())} n={len(te)}")

def stats(x, sl=None):
    net = x["net"].values
    if sl is not None:
        stopped = x["min_ratio"].values < 1 - sl
        net = np.where(stopped, -sl - 0.05 - COST, net)  # 5% extra slippage on the stop
    n = len(net)
    if n == 0:
        return dict(n=0)
    w = net > 0
    return dict(n=int(n), win_rate=round(float(w.mean()), 3),
                avg_win=round(float(net[w].mean()), 3) if w.any() else None,
                avg_loss=round(float(net[~w].mean()), 3) if (~w).any() else None,
                expectancy=round(float(net.mean()), 3), median=round(float(np.median(net)), 3),
                per_day=round(n / max(1, (x.mig_ts.max() - x.mig_ts.min()) / 86400), 1))

# ---------- rule grid (only pre-entry information) ----------
grid = {
    "max_grads_last_1h": [None, 10, 15, 20],
    "hours_utc": [None, (4, 12), (7, 12)],
    "min_reg_wr_6h": [None, 0.21, 0.26],
    "socials": [None, "telegram", "all3", "desc"],
}
def apply(x, r):
    m = np.ones(len(x), bool)
    if r["max_grads_last_1h"] is not None: m &= x.grads_last_1h.values <= r["max_grads_last_1h"]
    if r["hours_utc"] is not None:
        lo, hi = r["hours_utc"]; m &= (x.hour_utc.values >= lo) & (x.hour_utc.values < hi)
    if r["min_reg_wr_6h"] is not None: m &= x.reg_wr_6h.fillna(0).values >= r["min_reg_wr_6h"]
    s = r["socials"]
    if s == "telegram": m &= x.has_telegram.values == 1
    elif s == "all3": m &= x.n_socials.values == 3
    elif s == "desc": m &= x.desc_len.values > 80
    return x[m]

rows = []
for combo in itertools.product(*grid.values()):
    r = dict(zip(grid.keys(), combo))
    s = stats(apply(tr, r))
    if s["n"] >= 150:
        rows.append((r, s))
rows.sort(key=lambda t: (t[1]["win_rate"], t[1]["expectancy"]), reverse=True)
print("\nTop rules chosen on TRAIN, then scored on TEST:")
results = []
for r, s in rows[:8]:
    t = stats(apply(te, r))
    results.append({"rule": r, "train": s, "test": t})
    print(r, "\n   train", s, "\n   test ", t)

# ---------- gradient-boosted model on pre-entry features ----------
F = ["has_meta", "has_twitter", "tw_is_status", "tw_is_profile", "has_website", "has_telegram", "n_socials",
     "desc_len", "name_len", "sym_prior", "sol_chg_24h", "sol_chg_6h", "hour_utc", "weekday", "reg_n_6h",
     "reg_wr_6h", "grads_last_1h"]
clf = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=200,
                                     l2_regularization=1.0, random_state=7)
clf.fit(tr[F], tr["win"])
te["score"] = clf.predict_proba(te[F])[:, 1]
tr["score"] = clf.predict_proba(tr[F])[:, 1]
print("\nModel: test win rate by score decile (top = best)")
dec = pd.qcut(te["score"].rank(method="first"), 10, labels=False)
for k in range(9, -1, -1):
    print(k, stats(te[dec == k]))
model_top = {f"top{p}%": stats(te[te.score >= te.score.quantile(1 - p / 100)]) for p in (1, 2, 5, 10)}
print(model_top)

# combine model with MELT paper's on-chain risk score (out-of-sample, test period only)
both = te[te.ml_safe_prob.notna()].copy()
combo_res = {}
for q_m in (0.5, 0.7, 0.8):
    for q_s in (0.5, 0.7, 0.8):
        sel = both[(both.score >= both.score.quantile(q_m)) & (both.ml_safe_prob >= both.ml_safe_prob.quantile(q_s))]
        combo_res[f"score>=p{int(q_m*100)} & onchain>=p{int(q_s*100)}"] = stats(sel)
print("\nWith on-chain risk score (holder concentration, bundles, dev share, activity):")
for k, v in combo_res.items(): print(k, v)

# stop-loss check on the best test rule
best = results[0]["rule"]
sl_res = {f"SL{int(sl*100)}": stats(apply(te, best), sl=sl) for sl in (0.2, 0.3, 0.5)}
print("\nStop-loss on best rule (test):", sl_res)

# thresholds used by the live screener, chosen on train only
thr = float(tr["score"].quantile(0.90))
json.dump({
    "period": {"train": [fmt(tr.mig_ts.min()), fmt(tr.mig_ts.max())], "test": [fmt(te.mig_ts.min()), fmt(te.mig_ts.max())]},
    "baseline_test": stats(te), "baseline_all": stats(d),
    "rules": results, "model_top": model_top, "model_plus_onchain": combo_res, "stop_loss_best_rule": sl_res,
    "score_threshold_p90_train": thr, "cost_roundtrip": COST,
}, open(f"{HERE}/backtest_results.json", "w"), indent=1, default=str)
te[["mint_address", "mig_time", "name", "sym", "label", "net", "win", "score", "ml_safe_prob", "grads_last_1h",
    "hour_utc", "reg_wr_6h", "n_socials", "has_telegram", "min_ratio"]].to_csv(f"{HERE}/test_trades.csv", index=False)
print("\nsaved backtest_results.json, test_trades.csv")
