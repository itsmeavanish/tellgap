## TellGap: Regression found

`tellgap` 0.1.0.dev0 · corpus `otel-demo-checkout-slice` (public) · 15 captures · 3 scenarios · 3 failure classes

Scope `trace` · selection `workflow` · representation `K1` · repeats 5. A pass means no collision on the evaluated corpus. A fail is a reproducible witness.

| Comparison | Type | Baseline | Candidate | Verdict |
|---|---|---|---|---|
| `healthy` vs `payment_failure` | detection | apart | apart | unaffected |
| `healthy` vs `payment_unreachable` | detection | apart | apart | unaffected |
| `payment_failure` vs `payment_unreachable` | discrimination | apart | collides | **regression** |

Screen: **baseline** 3/3 scenarios ok; **candidate** 3/3 scenarios ok.

### Witnesses

**`payment_failure` vs `payment_unreachable`** (regression; 1 shared evidence vector)

- **W1** both now carry: `cart/POST /oteldemo.CartService/GetCart[UNSET], cart/POST[UNSET], cart/flagd.evaluation.v2.Service/ResolveBoolean[UNSET], cart/valkey-cart:6379[UNSET], checkout/POST[UNSET], checkout/oteldemo.CartService/GetCart[UNSET], checkout/oteldemo.CheckoutService/PlaceOrder[ERROR], checkout/oteldemo.CurrencyService/Convert[UNSET]×3, checkout/oteldemo.PaymentService/Charge[ERROR], checkout/oteldemo.ProductCatalogService/GetProduct[UNSET]×2, checkout/prepareOrderItemsAndShippingQuoteFromCart[UNSET], currency/oteldemo.CurrencyService/Convert[OK]×3, flagd/flagd.evaluation.v2.Service/ResolveBoolean[UNSET], flagd/resolveBoolean[UNSET]×2, product-catalog/astronomy-db[UNSET]×2, product-catalog/oteldemo.ProductCatalogService/GetProduct[UNSET]×2, quote/POST /getquote[UNSET], quote/calculate-quote[UNSET], quote/{closure}[UNSET], shipping/POST /get-quote[UNSET], shipping/POST[UNSET]`
  - at baseline only `payment_failure` had: `frontend-proxy/POST[UNSET], frontend/POST /api/checkout[UNSET]×2, payment/charge[ERROR], payment/oteldemo.PaymentService/Charge[ERROR]`
  - at baseline only `payment_unreachable` had: `frontend-proxy/POST[ERROR], frontend/POST /api/checkout[ERROR]×2`

Under the candidate, all 100 observations of `payment_failure` and all 100 observations of `payment_unreachable` are indistinguishable from the other class.

### Suggested restoration

**optimal** · give back 1 rule(s) · cost 400.0 (volume) · 2 subset(s) evaluated.

- `drop-payment`: `drop_spans` when `{"service": ["payment"]}`

Every subset was considered or validly ruled out; no cheaper restoration exists.

A suggested restoration never clears this check on its own: apply it and run the check again.

Exit code 1 (`regression_found`).
