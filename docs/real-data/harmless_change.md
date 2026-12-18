## TellGap: No regression on the evaluated corpus

`tellgap` 0.1.0.dev0 · corpus `otel-demo-checkout-slice` (public) · 15 captures · 3 scenarios · 3 failure classes

Scope `trace` · selection `workflow` · representation `K1` · repeats 5. A pass means no collision on the evaluated corpus. A fail is a reproducible witness.

| Comparison | Type | Baseline | Candidate | Verdict |
|---|---|---|---|---|
| `healthy` vs `payment_failure` | detection | apart | apart | unaffected |
| `healthy` vs `payment_unreachable` | detection | apart | apart | unaffected |
| `payment_failure` vs `payment_unreachable` | discrimination | apart | apart | unaffected |

Screen: **baseline** 3/3 scenarios ok; **candidate** 3/3 scenarios ok.

Exit code 0 (`no_regression_on_corpus`).
