"""Check which public endpoints answer from GitHub Actions; saves docs/data/probe.json."""
import json, os, time, requests
H = {"Accept": "application/json", "User-Agent": "Mozilla/5.0 (pipwise-meme-desk paper research)"}
out = {}
def hit(name, url, post=None):
    try:
        r = requests.post(url, json=post, headers=H, timeout=25) if post else requests.get(url, headers=H, timeout=25)
        out[name] = {"status": r.status_code, "len": len(r.text), "head": r.text[:2500]}
    except Exception as e:
        out[name] = {"err": repr(e)}
    time.sleep(3)
GT = "https://api.geckoterminal.com/api/v2/networks/solana"
for s in ["pool_created_at_desc", "h24_tx_count_desc"]:
    hit(f"gt_pumpswap_{s}", f"{GT}/dexes/pumpswap/pools?page=1&sort={s}")
hit("gt_trending_pumpswap", f"{GT}/trending_pools?page=1&include=dex")
RPC = "https://api.mainnet-beta.solana.com"
# pump.fun migration account seen in MELT (creator field of graduations)
mig = os.environ.get("MIG", "39azUYFWPz3VHgKCf3VChUwbpURdCHRxjWVowf5jUJjg")
hit("rpc_sigs_mig", RPC, {"jsonrpc": "2.0", "id": 1, "method": "getSignaturesForAddress", "params": [mig, {"limit": 20}]})
try:
    sigs = json.loads(out["rpc_sigs_mig"]["head"] if out["rpc_sigs_mig"]["len"] < 2500 else requests.post(RPC, json={"jsonrpc": "2.0", "id": 1, "method": "getSignaturesForAddress", "params": [mig, {"limit": 20}]}, timeout=25).text)["result"]
    out["rpc_sig_times"] = [s["blockTime"] for s in sigs]
    hit("rpc_tx0", RPC, {"jsonrpc": "2.0", "id": 1, "method": "getTransaction", "params": [sigs[0]["signature"], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}]})
    out["rpc_tx0"]["head"] = out["rpc_tx0"]["head"][:200]
    r = requests.post(RPC, json={"jsonrpc": "2.0", "id": 1, "method": "getTransaction", "params": [sigs[0]["signature"], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}]}, timeout=25).json()
    m = r["result"]["meta"]; out["rpc_tx0_mints"] = sorted({b["mint"] for b in m.get("postTokenBalances", [])}); out["rpc_tx0_logs"] = m.get("logMessages", [])[:25]
except Exception as e:
    out["rpc_err"] = repr(e)
hit("dexs_profiles_latest", "https://api.dexscreener.com/token-profiles/latest/v1")
os.makedirs("docs/data", exist_ok=True)
json.dump(out, open("docs/data/probe.json", "w"), indent=1)
print(json.dumps({k: (v.get("status") if isinstance(v, dict) and "status" in v else v) for k, v in out.items()}, indent=1)[:3000])
