# Calibration of rules version 1.0

Run it yourself with `make calibrate`. Each column shows how many charges scored at or above that number. "Flagged" uses the real cutoffs: fraud 60 or bank risk 70.

**What this proves:** the rules behave sensibly on made-up charges. The fraud patterns were invented by the same author as the rules, so these numbers say nothing about how the rules would do at a bank. The mix of charges is invented too, so no overall accuracy figure is given.

**What changed because of it:** the High band and the fraud flag moved from 70 to 60. On the tuning set this caught more fraud (online sprees without a test charge went from 14% to 46%) and still flagged none of the genuine charges. The check set uses different random people and was not used to choose the number.

**Known weak spots**
- A single large typed-in or overseas purchase usually lands in Review, not High. It looks too much like a genuine unusual purchase.
- One small online purchase is never caught. Nothing about it differs from normal shopping.
- About half of genuine first purchases at a new electronics shop land in Review. Review is a caution, not a flag.

## Tuning set

| Genuine | Charges | 30+ | 40+ | 50+ | 60+ | 70+ | 80+ | Flagged |
|---|---|---|---|---|---|---|---|---|
| Ordinary purchase | 400 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| Much larger than usual | 400 | 35% | 0% | 0% | 0% | 0% | 0% | 0% |
| New electronics shop | 400 | 48% | 22% | 0% | 0% | 0% | 0% | 0% |
| First day of a trip abroad | 400 | 20% | 8% | 5% | 0% | 0% | 0% | 0% |
| Three gifts in an hour | 400 | 20% | 7% | 1% | 0% | 0% | 0% | 0% |

| Fraud | Charges | 30+ | 40+ | 50+ | 60+ | 70+ | 80+ | Flagged |
|---|---|---|---|---|---|---|---|---|
| Stolen card used far away, 90 minutes later | 400 | 100% | 100% | 99% | 94% | 90% | 73% | 94% |
| Test charge, then online spree | 400 | 100% | 100% | 100% | 94% | 70% | 46% | 94% |
| Online spree, no test charge | 400 | 100% | 94% | 70% | 46% | 14% | 0% | 46% |
| Typed-in card number, large | 400 | 86% | 71% | 31% | 5% | 0% | 0% | 5% |
| Overseas online shop | 400 | 87% | 69% | 54% | 11% | 0% | 0% | 11% |
| One small online purchase | 400 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |

## Check set

| Genuine | Charges | 30+ | 40+ | 50+ | 60+ | 70+ | 80+ | Flagged |
|---|---|---|---|---|---|---|---|---|
| Ordinary purchase | 400 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| Much larger than usual | 400 | 31% | 0% | 0% | 0% | 0% | 0% | 0% |
| New electronics shop | 400 | 46% | 22% | 0% | 0% | 0% | 0% | 0% |
| First day of a trip abroad | 400 | 19% | 6% | 4% | 0% | 0% | 0% | 0% |
| Three gifts in an hour | 400 | 19% | 8% | 0% | 0% | 0% | 0% | 0% |

| Fraud | Charges | 30+ | 40+ | 50+ | 60+ | 70+ | 80+ | Flagged |
|---|---|---|---|---|---|---|---|---|
| Stolen card used far away, 90 minutes later | 400 | 100% | 100% | 100% | 94% | 92% | 73% | 94% |
| Test charge, then online spree | 400 | 100% | 100% | 100% | 93% | 72% | 43% | 93% |
| Online spree, no test charge | 400 | 100% | 93% | 72% | 43% | 13% | 0% | 43% |
| Typed-in card number, large | 400 | 84% | 67% | 35% | 7% | 0% | 0% | 7% |
| Overseas online shop | 400 | 85% | 69% | 51% | 13% | 0% | 0% | 13% |
| One small online purchase | 400 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
