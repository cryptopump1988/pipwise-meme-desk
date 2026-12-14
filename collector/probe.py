"""Check which public endpoints answer from GitHub Actions; saves docs/data/probe.json."""
import json, os, time, collections, requests
H = {"Accept": "application/json", "User-Agent": "Mozilla/5.0 (pipwise-meme-desk paper research)"}
out = {}
def hit(name, url):
    try:
        r = requests.get(url, headers=H, timeout=20)
        body = r.text
        out[name] = {"status": r.status_code, "len": len(body), "head": body[:1500]}
    except Exception as e:
        out[name] = {"err": repr(e)}
    time.sleep(2.2)
GT = "https://api.geckoterminal.com/api/v2/networks/solana"
dex = collections.Counter(); ex = {}
for p in range(1, 11):
    try:
        j = requests.get(f"{GT}/new_pools", params={"page": p, "include": "dex"}, headers=H, timeout=20).json()
        for x in j.get("data", []):
            d = x["relationships"]["dex"]["data"]["id"]; dex[d] += 1; ex.setdefault(d, x["attributes"].get("name"))
    except Exception as e:
        out["gt_new_pools_err"] = repr(e)
    time.sleep(2.2)
out["gt_new_pools_dex_counts"] = dict(dex); out["gt_new_pools_dex_example"] = ex
hit("gt_pumpswap_pools", f"{GT}/dexes/pumpswap/pools?page=1")
hit("gt_dexes_p1", f"{GT}/dexes?page=1")
hit("gt_dexes_p2", f"{GT}/dexes?page=2")
hit("pump_v3_complete", "https://frontend-api-v3.pump.fun/coins?offset=0&limit=5&sort=last_trade_timestamp&order=DESC&includeNsfw=true&complete=true")
hit("pump_v3_list", "https://frontend-api-v3.pump.fun/coins?offset=0&limit=3&sort=created_timestamp&order=DESC&includeNsfw=false")
hit("pump_adv_graduated", "https://advanced-api-v2.pump.fun/coins/graduated")
hit("pump_v1_list", "https://frontend-api.pump.fun/coins?offset=0&limit=3&sort=created_timestamp&order=DESC")
hit("dexs_search_pumpswap", "https://api.dexscreener.com/latest/dex/search?q=pumpswap")
hit("coingecko_sol", "https://api.coingecko.com/api/v3/simple/price?ids=solana&vs_currencies=usd")
os.makedirs("docs/data", exist_ok=True)
json.dump(out, open("docs/data/probe.json", "w"), indent=1)
print(json.dumps({k: (v.get("status") if isinstance(v, dict) and "status" in v else v) for k, v in out.items()}, indent=1)[:3000])
