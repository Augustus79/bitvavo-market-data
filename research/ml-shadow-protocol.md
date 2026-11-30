# ML 72h prospective shadow protocol

Status: pilot verified. Continuous tracking begins only after an isolated runner
can persist decisions and track exits. The pilot is excluded from evaluation.

## Frozen configuration

- Reuse the 2026 fold verified by the pilot. Keep the serialized classifier,
  threshold 0.01980859454146719, feature ordering and market universe fixed.
- Score completed one-hour candles every six hours UTC. Record the actual
  decision time. A slot first observed over 15 minutes late is recorded as
  missed. Do not recreate an executable quote retrospectively.
- Rank by score descending, then market ascending. Spot EUR only, two positions
  maximum, no duplicate markets, 50% of equity capped by cash. Run separate
  ledgers initialized at EUR 500 and EUR 3,000.
- Price virtual entries from observed asks and exits from observed bids across
  available depth. Apply 0.30% fee per side. Record timestamp, mid, spread,
  price impact and unavailable depth. Insufficient entry depth means no fill.
- Target +10%, stop -5% relative to the entry VWAP, or exit after 72 hours.
  If observations stop, flag the mark as stale and close at the first usable
  observed bid on resumption. Report observed sampling gaps. A candle may
  flag a missed touch but must not create an earlier hypothetical fill.
- Only public market data. Keep independent state from Pullback & Recovery.

## Criteria set before collection

- Review at 90 days. The first decision requires at least 30 closed trades
  and 95% of expected entry observations on time. If there are fewer trades,
  extend the window to at most 180 days, then report insufficient evidence.
- Evaluate the two ledgers separately. Require positive compounded net return
  and positive net expectancy after applying observed execution costs and fees.
  Recalculate with 15 extra basis points per side. Require positive net return
  under that stress. Also report bootstrap uncertainty by week and the share
  of P&L from the best week. If uncertainty still includes zero, classify the
  result as inconclusive even when point estimates pass.
- Pause the pilot for diagnostics at 15% drawdown in either ledger or if
  more than 5% of expected entry slots in seven days are missed. Record the
  breach without retroactively changing or deleting observations.
- Any change to the model or evaluation rules starts a new version and a
  new evaluation window.
