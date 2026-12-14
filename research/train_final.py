"""Train the graduation-score model, run the walk-forward test, and export every
series the dashboard draws (docs/data/backtest.json) plus the live model
(collector/model.pkl).

Strategy "Graduation Sniper v1" (paper only):
  ENTRY  buy a pump.fun coin at its graduation (migration) price when the model
         score >= the 98th percentile of training scores
  EXIT   sell inside the first hour after graduation (dataset's 1-hour outcome)
  COST   3% round trip (fees + slippage)
"""
import json, os, pickle
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
F = ["has_meta", "has_twitter", "tw_is_status", "tw_is_profile", "has_website", "has_telegram", "n_socials",
     "desc_len", "name_len", "sym_prior", "sol_chg_24h", "sol_chg_6h", "hour_utc", "weekday", "reg_n_6h",
     "reg_wr_6h", "grads_last_1h"]
COST, Q = 0.03, 0.98
PARAMS = dict(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=200, l2_regularization=1.0, random_state=7)

d = pd.read_csv(f"{HERE}/coins_features.csv").sort_values("mig_ts").reset_index(drop=True)
d["net"] = d["ret"] - COST
d["win"] = (d["net"] > 0).astype(int)
split = int(len(d) * 0.70)
tr, te = d.iloc[:split].copy(), d.iloc[split:].copy()

clf = HistGradientBoostingClassifier(**PARAMS).fit(tr[F], tr["win"])
tr["score"] = clf.predict_proba(tr[F])[:, 1]
te["score"] = clf.predict_proba(te[F])[:, 1]
thr = float(np.quantile(tr["score"], Q))
sel = te[te["score"] >= thr].copy()

def stats(x):
    n = x["net"].values
    w = n > 0
    return dict(n=int(len(n)), win_rate=float(w.mean()), avg_win=float(n[w].mean()), avg_loss=float(n[~w].mean()),
                expectancy=float(n.mean()), median=float(np.median(n)), not_high_risk=float((x["label"] != "high").mean()),
                trades_per_day=float(len(n) / ((x.mig_ts.max() - x.mig_ts.min()) / 86400)))

day = lambda ts: pd.to_datetime(ts, unit="s", utc=True).strftime("%Y-%m-%d")
out = {"strategy": "Graduation Sniper v1", "threshold": thr, "cost": COST,
       "train_period": [day(tr.mig_ts.min()), day(tr.mig_ts.max())],
       "test_period": [day(te.mig_ts.min()), day(te.mig_ts.max())],
       "n_total": int(len(d)), "test_all": stats(te), "test_selected": stats(sel)}

# equity curves (1 unit per trade): selected vs. buying every graduation, scaled to the same trade count
sel["cum"] = sel["net"].cumsum()
rng = np.random.default_rng(3)
base_sample = te.iloc[np.sort(rng.choice(len(te), len(sel), replace=False))]
out["equity"] = {"selected": sel["cum"].round(4).tolist(), "all": base_sample["net"].cumsum().round(4).tolist(),
                 "t": sel["mig_ts"].astype(int).tolist()}
out["deciles"] = []
dec = pd.qcut(te["score"].rank(method="first"), 10, labels=False)
for k in range(10):
    s = stats(te[dec == k]); out["deciles"].append({"decile": k + 1, "win_rate": s["win_rate"], "expectancy": s["expectancy"], "n": s["n"]})
# PnL-per-trade histogram (selected)
h, e = np.histogram(sel["net"].clip(-1, 3), bins=40, range=(-1, 3))
out["pnl_hist"] = {"counts": h.tolist(), "edges": e.round(3).tolist()}
# win rate by UTC hour (all test coins) and by graduation pace
out["by_hour"] = [{"hour": int(hh), "win_rate": float(g["win"].mean()), "n": int(len(g))} for hh, g in te.groupby("hour_utc")]
pace = pd.cut(te["grads_last_1h"], [-1, 10, 15, 20, 30, 45, 200], labels=["0-10", "11-15", "16-20", "21-30", "31-45", "46+"])
out["by_pace"] = [{"bucket": str(k), "win_rate": float(g["win"].mean()), "n": int(len(g))} for k, g in te.groupby(pace, observed=True)]
# rolling 200-trade win rate of all graduations (regime) and of the selected stream
out["rolling_all"] = te["win"].rolling(400).mean().dropna().iloc[::40].round(4).tolist()
# Monte Carlo: 100 future trades bootstrapped from selected test trades
mc = []
for _ in range(70):
    mc.append(np.cumsum(rng.choice(sel["net"].values, 100)).round(3).tolist())
pct = np.percentile(np.array(mc), [5, 25, 50, 75, 95], axis=0).round(3).tolist()
out["monte_carlo"] = {"paths": mc, "pct": pct}
# bootstrap posterior of mean PnL per trade
boots = np.array([rng.choice(sel["net"].values, len(sel)).mean() for _ in range(4000)])
bh, be = np.histogram(boots, bins=50)
out["posterior"] = {"counts": bh.tolist(), "edges": be.round(4).tolist(), "p_gt_0": float((boots > 0).mean()),
                    "ci95": np.percentile(boots, [2.5, 97.5]).round(4).tolist(), "mean": float(boots.mean())}
# feature structure: PCA of standardized features + correlation among regime signals
Z = te[F].fillna(0); Z = (Z - Z.mean()) / Z.std().replace(0, 1)
ev, evec = np.linalg.eigh(np.cov(Z.T.values))
idx = np.argsort(ev)[::-1]; ev, evec = ev[idx], evec[:, idx]
out["pca"] = {"explained": (ev[:4] / ev.sum()).round(3).tolist(),
              "loadings": sorted([{"f": F[i], "v": float(abs(evec[i, 0]))} for i in range(len(F))], key=lambda r: -r["v"])[:4]}
cc = ["grads_last_1h", "reg_wr_6h", "sol_chg_6h", "win"]
out["corr"] = {"cols": ["PACE", "REGIME", "SOL", "WIN"], "m": te[cc].corr().round(2).values.tolist()}
# feature importance by permutation (test win AUC drop) - simple, model-agnostic
from sklearn.metrics import roc_auc_score
base_auc = roc_auc_score(te["win"], te["score"])
imp = []
for f in F:
    X = te[F].copy(); X[f] = np.random.default_rng(0).permutation(X[f].values)
    imp.append({"f": f, "drop": float(base_auc - roc_auc_score(te["win"], clf.predict_proba(X)[:, 1]))})
out["importance"] = sorted(imp, key=lambda r: -r["drop"])[:10]
out["auc_test"] = float(base_auc)
# sample replay feed: last selected test trades (shown until the live collector has data)
cols = ["mint_address", "mig_ts", "name", "sym", "score", "net", "label", "grads_last_1h", "reg_wr_6h", "n_socials", "hour_utc"]
out["replay"] = sel[cols].tail(40).iloc[::-1].replace({np.nan: None}).to_dict(orient="records")

sol = pd.read_csv(f"{HERE}/data/sol_hourly.txt", sep="\t", header=None, names=["ts", "p"])
out["sol_hist"] = sol[sol.ts <= te.mig_ts.max()]["p"].tail(72).round(2).tolist()
os.makedirs(f"{ROOT}/docs/data", exist_ok=True)
json.dump(out, open(f"{ROOT}/docs/data/backtest.json", "w"), default=float)

# final live model on ALL data, same hyper-parameters; threshold = its own p98 on all data
final = HistGradientBoostingClassifier(**PARAMS).fit(d[F], d["win"])
live_thr = float(np.quantile(final.predict_proba(d[F])[:, 1], Q))
os.makedirs(f"{ROOT}/collector", exist_ok=True)
pickle.dump({"model": final, "features": F, "threshold": live_thr, "watch_threshold": float(np.quantile(final.predict_proba(d[F])[:, 1], 0.90))},
            open(f"{ROOT}/collector/model.pkl", "wb"))
print(json.dumps({k: out[k] for k in ["train_period", "test_period", "test_all", "test_selected", "auc_test", "threshold"]}, indent=1))
print("posterior", out["posterior"]["p_gt_0"], out["posterior"]["ci95"], "live_thr", live_thr)
print("importance", out["importance"][:6])
