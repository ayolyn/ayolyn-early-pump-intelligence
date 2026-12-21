# RISK MODEL & WALLET INTELLIGENCE

Risk classifications are **automated screening signals, not guarantees of safety**.

## Classifications
- `LOW RISK SIGNALS` — All critical risk fields are available and no warning flags triggered.
- `MODERATE RISK SIGNALS` — 1–2 non-fatal risk flags triggered; still eligible if score qualifies.
- `HIGH RISK SIGNALS` — Hard rejection triggered or >= 3 accumulated risk flags. Blocks alerts and paper trades.
- `INSUFFICIENT DATA` — Critical market/price or holder-concentration data is unavailable. **Cannot auto-pass**; blocks alerts and paper trades.

## Hard Rejection Overrides
Any of the following immediately hard-rejects a token regardless of its raw opportunity score:
1. Creator sold tokens during the early launch window (`CREATOR_DUMPING`).
2. Serial creator early-dump history (`>= 2` prior early dumps).
3. Extreme creator ownership (`>= 30%` of supply).
4. Extreme top-10 holder concentration (`>= 70%` of supply).
5. High-confidence coordinated wallet cluster (e.g., `>= 5` distinct wallets buying in the identical slot or `>= 3` early buyers sharing a recorded funding source).
6. Wash-trading indicators across `>= 2` wallets (wallets both buying and selling `>= 2` times each in the early window).
7. Severe selling pressure (`>= 80%` sell volume with `>= 5` sells).
8. Critically low exit liquidity (`< $400`).
9. Missing critical data (`token_price`, `holder_concentration`, or `>= 2` unavailable critical fields).

## Observed Facts vs. Heuristic Conclusions
`WalletAnalyzer` explicitly separates observed on-chain facts (slot numbers, wallet counts, recorded funding addresses) from heuristic interpretations and assigns `LOW`, `MEDIUM`, or `HIGH` confidence levels without assuming two wallets necessarily belong to the same individual.
