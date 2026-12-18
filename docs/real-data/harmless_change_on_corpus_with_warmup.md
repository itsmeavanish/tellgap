## TellGap: Insufficient evidence

`tellgap` 0.1.0.dev0 · corpus `otel-demo-checkout-slice` (public) · 18 captures · 3 scenarios · 3 failure classes

Scope `trace` · selection `workflow` · representation `K1` · repeats 5. A pass means no collision on the evaluated corpus. A fail is a reproducible witness.

| Comparison | Type | Baseline | Candidate | Verdict |
|---|---|---|---|---|
| `healthy` vs `payment_failure` | detection | unknown | unknown | unevaluable (unstable) |
| `healthy` vs `payment_unreachable` | detection | unknown | unknown | unevaluable (unstable) |
| `payment_failure` vs `payment_unreachable` | discrimination | unknown | unknown | unevaluable (unstable) |

Screen: **baseline** 0/3 scenarios ok; **candidate** 0/3 scenarios ok.

Exit code 3 (`insufficient_evidence`).
