"""Build one table of graduated pump.fun coins with only features known at the
moment of migration (graduation), plus the outcome of a buy at the migration price.

Source: MELT dataset (git-disl/MELT, CC BY-NC 4.0) - 41,470 pump.fun coins that
graduated between Dec 2024 and Mar 2025.
  min_ratio    = lowest price in the first 20 min after migration / migration price
  return_ratio = dataset's return for a buy at migration and a sale in the first hour
"""
import json, re, os, sys
import numpy as np, pandas as pd

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

lab = pd.read_csv(f"{D}/label.csv")
ml = pd.read_json(f"{D}/memecoin_list.jsonl", lines=True)[["token_address", "timestamp"]]
ml = ml.drop_duplicates("token_address").rename(columns={"token_address": "mint_address", "timestamp": "mig_ts"})
md = pd.read_json(f"{D}/metadata.jsonl", lines=True).drop_duplicates("address")
md = md.rename(columns={"address": "mint_address"})

df = lab.merge(ml, on="mint_address", how="left").merge(md, on="mint_address", how="left")
df["mig_ts"] = df["mig_ts"].astype("int64")
df = df.sort_values("mig_ts").reset_index(drop=True)
df["mig_time"] = pd.to_datetime(df["mig_ts"], unit="s", utc=True)

# ---- metadata / socials -------------------------------------------------
def s(x):
    return x if isinstance(x, str) else ""
df["has_meta"] = df["name"].notna().astype(int)
df["tw"] = df["twitter"].map(s)
df["has_twitter"] = (df["tw"] != "").astype(int)
df["tw_is_status"] = df["tw"].str.contains(r"/status/", regex=True).astype(int)  # links a tweet, not an account
df["tw_is_profile"] = ((df["has_twitter"] == 1) & (df["tw_is_status"] == 0) &
                       df["tw"].str.contains(r"(x\.com|twitter\.com)/[A-Za-z0-9_]+/?$", regex=True)).astype(int)
df["has_website"] = (df["website"].map(s) != "").astype(int)
df["has_telegram"] = df["telegram"].map(s).str.contains("t.me", regex=False).astype(int)
df["n_socials"] = df[["has_twitter", "has_website", "has_telegram"]].sum(axis=1)
df["desc_len"] = df["description"].map(s).str.len()
df["name_len"] = df["name"].map(s).str.len()
df["sym"] = df["symbol"].map(s).str.upper().str.strip()

# copycat: how many coins with the same ticker graduated before this one
df["sym_prior"] = df.groupby("sym").cumcount()
df.loc[df["sym"] == "", "sym_prior"] = 0

# ---- time / SOL regime --------------------------------------------------
sol = pd.read_csv(f"{D}/sol_hourly.txt", sep="\t", header=None, names=["ts", "sol"])
sol = sol.sort_values("ts")
hr = (df["mig_ts"] // 3600) * 3600
solmap = dict(zip(sol.ts, sol.sol))
def sol_at(t):
    return solmap.get(t, np.nan)
df["sol_now"] = (hr - 3600).map(sol_at)              # last closed hour, no look-ahead
df["sol_chg_24h"] = df["sol_now"] / (hr - 3600 * 25).map(sol_at) - 1
df["sol_chg_6h"] = df["sol_now"] / (hr - 3600 * 7).map(sol_at) - 1
df["hour_utc"] = df["mig_time"].dt.hour
df["weekday"] = df["mig_time"].dt.weekday

# ---- meme-market regime from earlier graduations whose 1h result is known ----
t = df["mig_ts"].values
win_raw = (df["return_ratio"].values > 0).astype(float)
cs = np.concatenate([[0], np.cumsum(win_raw)])
def window_stats(lo_sec, hi_sec):
    lo = np.searchsorted(t, t - lo_sec, side="left")
    hi = np.searchsorted(t, t - hi_sec, side="right")
    n = hi - lo
    wr = np.where(n > 0, (cs[hi] - cs[lo]) / np.maximum(n, 1), np.nan)
    return n, wr
# results known only 1h after migration -> use coins that migrated 1h-7h ago
df["reg_n_6h"], df["reg_wr_6h"] = window_stats(7 * 3600, 3600)
# graduation pace: coins graduated in the last 1h (count only, no outcome needed)
lo = np.searchsorted(t, t - 3600, side="left")
df["grads_last_1h"] = np.arange(len(t)) - lo

# ---- out-of-sample model scores from the MELT paper (last 30% of time) ----
preds = []
for f in os.listdir(D):
    if f.endswith(".csv") and "_pred_" in f:
        p = pd.read_csv(f"{D}/{f}")[["mint", "prob"]].rename(columns={"mint": "mint_address", "prob": f.split("_pred")[0]})
        preds.append(p.set_index("mint_address"))
if preds:
    P = pd.concat(preds, axis=1)
    P["ml_safe_prob"] = P.mean(axis=1)   # ensemble: probability the launch is NOT high-risk
    df = df.merge(P[["ml_safe_prob"]], left_on="mint_address", right_index=True, how="left")

df["ret"] = df["return_ratio"].clip(upper=10.0)   # cap +1000% so a few outliers can't carry the average
out = os.path.join(os.path.dirname(D), "coins_features.csv")
keep = ["mint_address", "mig_ts", "mig_time", "name", "sym", "label", "manipulated", "min_ratio", "return_ratio", "ret",
        "has_meta", "has_twitter", "tw_is_status", "tw_is_profile", "has_website", "has_telegram", "n_socials", "desc_len",
        "name_len", "sym_prior", "sol_now", "sol_chg_24h", "sol_chg_6h", "hour_utc", "weekday", "reg_n_6h", "reg_wr_6h",
        "grads_last_1h", "ml_safe_prob"]
df[keep].to_csv(out, index=False)
print("rows", len(df), "->", out)
print(df[keep].describe().T[["mean", "50%"]])
