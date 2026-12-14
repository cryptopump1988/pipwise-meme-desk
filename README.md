# Pipwise Meme Desk

Pump.fun graduation screener with a backtested entry filter, a live **paper** collector on GitHub Actions, a website (GitHub Pages) and an Android APK. Paper signals only: nothing here buys, sells or connects a wallet.

- Website: https://cryptopump1988.github.io/pipwise-meme-desk/docs/
- APK: https://github.com/cryptopump1988/pipwise-meme-desk/releases/latest/download/pipwise-meme-desk.apk

## Strategy: Graduation Sniper v1
- **Entry:** paper-buy a pump.fun coin at its graduation (move to PumpSwap) when the model score is at or above the buy line (98th percentile of training scores).
- **Exit:** sell 60 minutes after graduation.
- **Cost:** 3% round trip assumed for fees and slippage.
- **Score inputs (all known at entry):** graduations in the last hour, win rate of coins that graduated 1 to 7 hours earlier, socials (X, website, Telegram), description length, hour of day, SOL trend, copycat ticker count.

## Backtest (walk-forward, out-of-sample)
Data: MELT dataset ([git-disl/MELT](https://github.com/git-disl/MELT), CC BY-NC 4.0): 41,470 pump.fun graduations, 2024-12-09 to 2025-02-28. Trained on 2024-12-09 to 2025-01-30, tested on 2025-01-30 to 2025-02-28.

| | Buy every graduation | Model picks |
|---|---|---|
| Trades | 12,442 | 326 |
| Win rate | 18.8% | 38.7% |
| Average win | +167% | +93% |
| Average loss | -72% | -56% |
| Expectancy per trade | -27.1% | +1.5% |
| Not high-risk (dataset label) | 14.2% | 18.1% |

Bootstrap: chance the picks' true average is above zero = 60%, 95% range -9.8% to +13.8% per trade. **No rule tested reached a 60% win rate out-of-sample.**

Not testable with this data: take-profit or trailing exits (the dataset has no high price after graduation), on-chain holder/dev/bundle filters on the live side, and anything after Feb 2025. The live paper collector records prices after each graduation so these can be tested going forward.

## Layout
- `research/` dataset build, rule search (`backtest.py`) and final model + dashboard export (`train_final.py`)
- `collector/` live collector run by `.github/workflows/collect.yml` every 10 minutes (graduations from the public Solana RPC, prices and token info from GeckoTerminal)
- `docs/` website (GitHub Pages from `/docs`), `docs/data/*.json` data files
- `android/` WebView app, built by `.github/workflows/build-apk.yml`
