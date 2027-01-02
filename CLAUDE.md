# CLAUDE.md: Card Fraud and Risk

Single source of truth for this project. **Status: stages 0 to 4 built (local setup, scoring, database, mock data, API, sign-in, web pages and agents). The agents passed their first live check on Claude Sonnet 4.6 on 2027-01-02 (section 7). The code for stage 5, AWS, is written and was tried only against a simulated AWS. No AWS resources exist yet: the owner follows `docs/aws-setup.md` first.**
Last updated: 2027-01-02.

## 0. How to use this file

- Read it before every request. Update it in the same turn as any request, step or clarification that changes something.
- When something changes: edit the section it affects, then add a row to the decision log (section 16). Remove what is no longer true.
- **Agreed** means the owner asked for it. **Default** means Claude proposed it and the owner can change it. Open questions are in section 15.
- Do not start a build stage while an open question marked "blocks" that stage is unanswered.
- Visual version of the architecture and charge flow: `docs/architecture.html`. Update it when sections 3, 6 or 7 change.
- **This repository is public.** Never put passwords, keys, AWS account IDs, email addresses, the owner's name, the real domain or real card data in it. `example.com` stands for the real domain.
- Private details, such as the domain, belong in `CLAUDE.local.md`. Git ignores it and Claude Code loads it beside this file.
- Claude Code loads this whole file each session. If it becomes unwieldy during the build, ask the owner before moving detail into `docs/`.

## 1. Goal and scope

A web app, hosted on AWS, that checks a pending card charge against the cardholder's known history and reports fraud, bank risk and tip problems using an agentic AI flow. It is a practice project for fraud and risk assessment theory, using made-up data.

**Agreed**
- The cardholder signs in and enters or uploads transactions. The app is useful to a bank's fraud analyst.
- Charges can include tips, and the app helps prevent overtipping.
- A login page with sign-up, unique usernames, and instances in an auto scaling group.
- The owner has a domain at an outside registrar, written here as `example.com`, and an existing AWS account. The domain is unused apart from forwarding, so the app can use all of it.
- Cost is kept down by suspending the app and turning it on only when in use (section 14).
- Route 53 routes to the app, as in the original request.
- Four front end parts: charge form with optional tip, CSV upload, CSV download, fraud/risk result.
- A database, with an entry flagged when its risk is too high.
- Five mock cardholders, each with a login, plus one analyst login with its own review pages. Security groups and IAM that prevent unauthorized access.
- Ideally cardholders see fraud and the bank alone sees risk. The demo shows both, with a disclaimer.
- Code goes in the owner's public GitHub repository, `card-fraud-and-risk`. Implementation uses Claude Code in the macOS terminal.

**Out of scope for version 1:** real card networks, real payments or blocking, real bank data, trained machine learning models, multiple cards per person, mobile apps.

## 2. Fraud, risk and tips are three separate results

| Result | Question it answers | Intended audience |
|---|---|---|
| **Fraud score** (0-100) | How unlike this cardholder is the charge? | Cardholder and analyst |
| **Risk score** (0-100) | How exposed is the bank if it approves the charge? | Analyst only, plus the demo panel |
| **Tip check** | Is the tip unusual, a likely mistake, or already included? | Cardholder and analyst |

An overtip is usually a mistake, not fraud, so it has its own result and barely moves the fraud score. Scores are points from rules, not probabilities. Never label them as a percentage chance.

### Who sees what (Default)
- **Cardholder page:** fraud score, plain reasons and tip check.
- **Demo panel on the cardholder page:** the risk score in a separate box headed "Bank view", with the disclaimer. Controlled by the server setting `DEMO_SHOW_RISK` (on for the demo). When off, the API leaves risk out of the response. Hiding it only in the browser is not acceptable.
- **Analyst page:** everything, including signals, agent steps and risk. Uses the analyst login.

Disclaimer text:
> Demonstration only. These scores come from made-up data and simple rules, and they are not a bank decision. A real bank would keep its internal risk score private.

### What the regulation covers
US rules do not ban telling a customer about suspected fraud. They ban disclosing a suspicious activity report (SAR), or anything that reveals one exists ([31 CFR 1020.320](https://www.law.cornell.edu/cfr/text/31/1020.320)). A joint statement of 2026-09-02 says banks may discuss the underlying facts and transactions, but it is not a safe harbor ([summary](https://www.mofo.com/resources/insights/260904-regulators-clarify-banks-may-discuss-suspicious-activity)). Keeping risk scores internal is a sensible design choice here, not a rule we can cite. So the app never mentions, stores or simulates SARs, and the disclaimer does not claim that showing a score is illegal. This is not legal advice.

## 3. Architecture

```mermaid
flowchart TB
  U[Browser] -. looks up example.com .-> R53[Route 53]
  R53 -. points to .-> CF
  U -- HTTPS --> CF[CloudFront]
  CF -- pages --> WEB[(S3 private bucket: React pages)]
  CF -- "/api requests, HTTPS + secret header" --> GW[API Gateway]
  GW -- private VPC link --> ALB
  subgraph VPC[VPC across 2 availability zones]
    ALB[Internal load balancer]
    ALB --> API[API instances, auto scaling group]
    WRK[Worker instances, auto scaling group]
    API --> PG[(RDS PostgreSQL)]
    API --> VK[(ElastiCache Valkey)]
    WRK --> PG
    WRK --> VK
  end
  API --> COG[Cognito]
  WRK --> BR[Claude on Amazon Bedrock]
```

| Layer | Choice (Default) | Why |
|---|---|---|
| Region | us-east-1, 2 availability zones | Broad service coverage |
| Address | `example.com`, managed by Route 53, with a certificate from AWS Certificate Manager | Own name; Route 53 used as asked |
| Front end | React + TypeScript (Vite) in S3 behind CloudFront | All on AWS; stays online while the rest sleeps |
| Way in to the API | CloudFront forwards `/api` to an API Gateway HTTP API, then a private VPC link to the load balancer | Address of the API never changes between sleeps; browser sees one site, so cookies stay simple; load balancer is not public |
| API | Python 3 + FastAPI in Docker on EC2 | One language for API, scoring and agent |
| Worker | Same image, different start command | Agent calls never tie up web requests |
| Sign-in | Cognito, called by our API from our own pages | We never store passwords |
| Database | PostgreSQL on RDS | History queries, unique constraints, row-level security |
| Cache | ElastiCache for Valkey | Sessions shared by all instances (section 9) |
| AI | Claude Sonnet 4.6 on Bedrock, `us.anthropic.claude-sonnet-4-6` | Stays in AWS, access through IAM (section 7) |
| Infrastructure | Terraform | Repeatable create and destroy |
| Instances | t4g (ARM) | Matches images built on an Apple silicon Mac |

### Web address: registrar, Route 53 and CloudFront

The app lives at `https://example.com`, and `www.example.com` redirects to it. The owner keeps the domain registered and renewed at the registrar; no transfer is needed. All of its DNS moves to Route 53.

**The current forwarding stops when the nameservers change (step 3).** Anyone using the domain to reach the other site will get this app instead. The other domain itself is not affected. If the forwarding must stay, use a subdomain such as `fraud.example.com`: add four NS records for `fraud` at the registrar and leave the nameservers alone.

**Setup order (stage 5)**
1. Create a Route 53 hosted zone for `example.com` in the `base` stack. AWS gives it four nameservers.
2. The owner checks the registrar before the change: write down the forwarding address, look for email (MX) or other records to copy to Route 53, and turn DNSSEC off if it is on.
3. The owner replaces the domain's nameservers with the four from Route 53. To undo this, switch back to the registrar's own nameservers and add the forwarding again.
4. Check that the domain resolves to Route 53 before going on.
5. Request the certificate for `example.com` and `www.example.com` **in us-east-1**, which [CloudFront requires](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cnames-and-https-requirements.html). Prove ownership with DNS records in Route 53. [It fails after 72 hours](https://docs.aws.amazon.com/acm/latest/userguide/dns-validation.html) if step 3 is wrong. Keep the records, because renewal needs them.
6. Add both names and the certificate to CloudFront, then add Route 53 alias records pointing to CloudFront.

- Between steps 3 and 6 the domain shows nothing. This is acceptable because it is only a placeholder.
- Terraform applies this in two passes, with steps 2 to 4 between them. `docs/aws-setup.md` has the commands.
- Never recreate the hosted zone. A new zone gets different nameservers, and the nameservers set at the registrar would stop working.
- The `cloudfront.net` address still exists. Redirect it to our name, and accept API requests only when `Origin` is our name.
- The domain name does not say what the app is, so the sign-in page and every other page state that this is a fraud and risk demonstration using made-up data.
- **Cost:** $0.50 a month for the hosted zone. Domain renewal is paid at the registrar as now.
- **While asleep:** Route 53, the certificate, CloudFront and the pages stay up, so the usual address shows "The demo is asleep".

Considered and dropped: Vercel hosting, the free `cloudfront.net` address as the main address, and a public load balancer. The `cloudfront.net` address remains the fallback if the domain is not ready.

**CloudFront rules** (checked 2026-12-29)
- **Send `/api` through API Gateway, not a CloudFront VPC origin.** A VPC origin is tied to one load balancer, must be detached before deletion ([API](https://docs.aws.amazon.com/cloudfront/latest/APIReference/API_DeleteVpcOrigin.html)), and takes [up to 15 minutes](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-vpc-origins.html) to deploy. Our load balancer is deleted at every sleep, so each wake would be slower. API Gateway's address never changes.
- We use CloudFront's pay-as-you-go prices, whose [free tier](https://aws.amazon.com/cloudfront/faqs/) covers 1 TB and 10 million requests a month. No plan to sign up for. CloudFront's [free flat-rate plan](https://aws.amazon.com/cloudfront/pricing/) covers 1 million requests and 100 GB a month, but excludes private VPC origins. That is another reason for API Gateway. Accounts on the AWS free tier plan [cannot use it](https://docs.aws.amazon.com/PricingPlanManager/latest/UserGuide/plans.html), and would pay by use instead. 
- CloudFront adds a secret header and [overwrites any copy a visitor sends](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/add-origin-custom-headers.html). The API rejects requests without it, so nobody can go around CloudFront.
- Turn caching off for `/api` and send `Cache-Control: no-store`. Forward cookies and query strings, but not the visitor's `Host` header, which API Gateway would reject.
- Pages and API share one address, so the session cookie is first-party. Do not set a cookie `Domain`.
- Visitors can send a fake `X-Forwarded-For`. Rate limits use `CloudFront-Viewer-Address`, which CloudFront sets itself, and only when the secret header is right.
- The route from API Gateway to the load balancer is in `runtime`, because it names the load balancer. While asleep, API Gateway answers 404 without our `detail` field, which the page shows as "The demo is asleep".
- Handle page addresses such as `/transactions` with a small CloudFront Function. CloudFront's custom error pages apply to the whole site and would hide the API's own 404 answers.
- The pages bucket is private and readable only by this CloudFront distribution.
- API Gateway limits are 30 seconds and 10 MB per request. Agent work runs in the background and CSV files are capped at 5 MB, so both fit.

### What happens when a charge is checked
1. Browser sends the charge with an idempotency key. The API checks session, input and rate limit.
2. API saves the charge as `pending`, runs the scoring rules, saves the scores and flag, and queues agent work when at least one signal fired.
3. API returns at once with the rule-based result. The page shows it, labelled "Reviewing details".
4. The worker runs the agent flow, applies the limits in section 7 and saves the final result.
5. The page polls every 2 seconds and updates. After 60 seconds it stops and keeps the rule-based result with "Detailed review unavailable".

The user always gets an answer, even if Bedrock is down.

## 4. Screens and user experience

1. **Sign in / create account.** Username, email, password; then an emailed code. Password reset by email. Wrong sign-in always says "Username or password is incorrect."
2. **Check a charge** (cardholder home). Form on top, result below it on the same page.
3. **My transactions.** Table with filters, CSV upload, CSV download, flagged entries marked.
4. **Analyst queue.** The analyst lands here after signing in. Open flags, highest risk first, with filters for cardholder, trigger and state.
5. **Case detail.** The charge, fraud and risk scores, signals with their evidence, agent steps, tip check and the cardholder's recent history.

### What the analyst can do (Default)
- **Clear:** the charge becomes `posted` and joins the person's normal history. **Confirm fraud:** it stays out of history for good. Both need a short note and are written to the audit log.
- A decision can be changed later. The earlier one stays in the audit log.
- The analyst cannot add, upload or edit transactions, so the reviewer never changes the evidence.
- The cardholder sees "Cleared" or "Confirmed as fraud" on the charge, never the analyst's note. For a flag caused only by risk, they see nothing unless demo mode is on.
- The analyst account is created by the seed script. Sign-up can never create one.

### Charge form: are more input lines needed?
Yes. One line cannot support location, entry method or timing checks.

| Field | Required | Notes |
|---|---|---|
| Merchant name | Yes | |
| Merchant category | Yes | List: grocery, restaurant, travel, electronics, and so on |
| Purchase amount | Yes | Before tip |
| Currency | Yes | Defaults to the home currency |
| Date and time | Yes | Defaults to now, with time zone |
| Country and city | Yes | City picker from a bundled list with coordinates |
| Entry method | Yes | Chip, contactless, swipe, typed in, online |
| **Add a tip** (opens the next two) | No | |
| Tip | If opened | Switch between amount and percent; shows the total live |
| Service charge already included | No | Yes or no. Catches tipping twice |

The app calculates total, tip percent, recent activity and history itself. For online purchases, city becomes optional and the country is the merchant's.
Never ask for a card number, expiry date or security code.

### States to design
- **New user, no history:** explain that results have low confidence and offer the CSV upload and sample file.
- **Demo asleep:** if the API does not answer, the page says so instead of showing an error.
- **Loading, partial result, agent failed, session expired** (keep the typed form), **no flagged entries**.
- A session that ends opens a sign-in box over the page. The first load after signing out shows the sign-in page.
- The tip warning appears while typing, before the charge is sent, with a button that changes it to the usual tip.
- The demo panel shows how the risk score adds up.
- If the detailed review changes the score, the page says from what to what.
- The analyst's case page shows the agent's summary, any change to the score, each lookup with what it found, and the time and tokens used.
- Color is never the only signal: each band also has a word. All controls work by keyboard and on a phone.

## 5. CSV rules

Columns, used for both upload and download:
`transaction_time, merchant_name, merchant_category, purchase_amount, tip_amount, service_charge, currency, country, city, entry_method, status`

- `transaction_time` is ISO 8601 with an offset, for example `2026-11-03T18:42:00-06:00`.
- `service_charge` is `yes` or `no`: whether the purchase amount already includes one. Blank means `no`.
- `status` is `posted` or `pending`. **Posted rows are history. Pending rows are checked.** Blank means `posted`.
- Limits: UTF-8, 5 MB, 5,000 rows, 50 pending rows, because each is scored during the request. 100 pending rows with a full history took 15 seconds on a fast computer, and API Gateway stops at 30. A sample file can be downloaded.
- Upload shows a preview with row-level errors first. On confirm, valid rows are imported and rejected rows can be downloaded with reasons.
- Uploading the same file twice adds nothing, and neither does uploading a download, because rows are compared with every charge the person already has. The duplicate key includes an occurrence number, so two genuine identical purchases in one file are both kept.
- Reject the file if a value looks like a real card number (13-19 digits that pass the Luhn check).
- Download adds fraud score, fraud band and tip result. Risk is in the analyst's download only, even in demo mode.
- On download, text cells starting with `=`, `+`, `-` or `@` are escaped so spreadsheets do not run them.

## 6. Scoring rules, version 1 (Default)

Rules run in code and give the same answer every time. Points and cutoffs are demo values, not industry figures. They live in `backend/fraud_app/scoring/rules.py` and each assessment records its `rules_version`.

### Fraud score: add points, cap at 100

| Code | Signal | Points |
|---|---|---|
| F1 | Purchase far above this person's normal for the category | 10 / 20 / 30 at 2.5 / 3.5 / 5 deviations |
| F2 | 3+ large purchases in 60 minutes (25), or 5+ of any size in 10 minutes (15) | Higher of the two |
| F3 | Impossible travel: two in-person purchases over 300 km apart at over 900 km/h | 35 |
| F4 | New country (15), or new city over 300 km from any seen before (8) | Higher of the two |
| F5 | Typed in (15), swipe when they normally use chip (10), first online purchase (10) | One applies |
| F6 | Hour of day holding under 2% of their history | 5 |
| F7 | New merchant in a category often targeted: gift cards, electronics, money transfer, crypto | 10 |
| F8 | Purchase of $2 or less at a new online merchant, then a large purchase within 24 hours | 20 |
| F9 | Currency never used before | 5 |
| F10 | Same merchant and amount within 10 minutes | 10 |
| F11 | Tip result is "Likely a mistake" | 5 |

- F1 uses the median and median absolute deviation of log amounts, with a minimum spread so identical past amounts do not break it. Needs 5 purchases in the category, otherwise uses all categories, and needs 10 overall.
- "Large" means above the person's own 90th percentile, and needs 10 past purchases.
- F2, F3, F8 and F10 look at every charge in the 24 hours before, including pending and flagged ones, unless confirmed as fraud. The other signals use history only.
- F3 ignores online and typed-in charges, because the card was not at a known place. F4 always counts home as known.
- F6 needs 50 past purchases and uses the local hour where the charge happened.
- Bands: **Low** 0-29, **Review** 30-59, **High** 60-100.
- Confidence: **Low** under 10 past transactions, **Medium** 10-49, **High** 50+. With low confidence and a total of $500 or more, the band is at least Review.

### How this compares with the industry (checked 2026-12-31)

**No public standard says how many points a signal is worth.** Card networks and vendors publish score ranges, not weights. Real scores come from models trained on large sets of confirmed fraud. Every point value above is Claude's own starting number.

| Topic | Published practice | Ours |
|---|---|---|
| Method | Trained models score, then rules decide what to do ([Visa](https://www.visa.com/en-us/thought-leadership/risk-fraud/what-is-fraud-scoring)) | Fixed points, because we have no labelled fraud to train on |
| Scale | Visa and Stripe 0-99, [FICO Falcon 1-999](https://www.fico.com/blogs/it-s-black-friday-who-s-protecting-your-card) | 0-100 |
| Cutoffs | Stripe defaults: 65 elevated, 75 high ([docs](https://docs.stripe.com/radar/risk-evaluation)). Card issuers set their own and retune them | Review 30, High 60. Similar numbers do not mean similar risk, because each scale differs |
| Comparing with the person's own history | Standard. Falcon profiles each card and customer; one [study](https://albahnsen.github.io/files/Feature%20Engineering%20Strategies%20for%20Credit%20Card%20Fraud%20Detection_published.pdf) uses windows from 1 hour to 7 days, by country, merchant and entry mode, and usual hours | Same idea: F1, F2, F4-F7, F9. Fewer signals and simpler windows |
| Impossible travel | Sign-in security tools use about [900-1,000 km/h](https://workos.com/blog/impossible-travel.md); one rule adds a [500 km minimum](https://docs.datadoghq.com/security/default_rules/ping-one-pingone-alert-impossible-travel-authentication-attempt) | 900 km/h and 300 km |
| Online purchases | More fraud than in person: 19.2 against 1.0 basis points in Australia, 10.3 against 0.7 in the European Economic Area ([Kansas City Fed](https://www.kansascityfed.org/research/payments-system-research-briefings/new-data-on-card-present-and-card-not-present-fraud-rates-in-the-united-states/)) | First online purchase raised from 5 to 10 points because of this |
| False alarms | Common. One [vendor's analysis](https://info.rippleshot.com/blog/the-problem-with-score-based-decline-rules) saw about 5 good charges flagged per fraud below a Falcon score of 900, near 1 to 1 at 950+ | None of our made-up genuine charges were flagged (`docs/calibration.md`). Real life would be worse |
| Tips | US average 19.2% at full-service restaurants, Q3 2026 ([Toast](https://pos.toasttab.com/blog/data/restaurant-tipping-trends)). No standard for "too much" found | Usual tip raised from 18% to 19%; the 25% and 50% limits are ours |
| Bank risk score | Each bank's own; no public formula found | The 0.6 weight and all its parts are ours |

**Calibration (done in stage 1, rerun with `make calibrate`):** labelled normal and fraudulent mock charges, separate from the five demo charges, are scored at several cutoffs. Results and weak spots are in `docs/calibration.md`. Because of it, the High band and fraud flag moved from 70 to 60. This proves the rules behave sensibly on our made-up data, not that they would work at a bank.

### Risk score
`risk = 0.6 x fraud + exposure + entry method + past flags`, rounded, maximum 100.

| Part | Points |
|---|---|
| Exposure (total in USD) | under 100: 0, 100+: 5, 500+: 10, 2,000+: 15, 5,000+: 20 |
| Entry method | chip or contactless 0, online 5, swipe or typed in 10 |
| Flags in the last 90 days, not counting cleared ones | none 0, one 5, two or more 10 |

### Flagging
Flag the entry when **fraud is 60 or more, or risk is 70 or more**. Store the time, reason codes and which score caused it. A cardholder is not told about a flag caused only by risk unless demo mode is on.

### Tip check
Tip percent = tip / purchase before tip. No tip gives no result. Checked in this order:
1. Tip of $5 equivalent or less: **Usual**.
2. Over 50%, or 10 times their usual tip: **Likely a mistake**. Shows their usual tip as a suggestion.
3. Service charge included and tip over 10%: **Already included**.
4. Over 25% and more than 10 points above their usual percent: **Higher than usual**.
5. Otherwise: **Usual**. With fewer than 3 past tips in that category, use 19% as the usual percent and say so.

### What counts as history
Only `posted` transactions of the same user, dated before the charge, and not confirmed as fraud. A flagged charge stays out until cleared, so fraud cannot teach the system that it is normal.

**When a checked charge becomes `posted` (Default):** Low band charges post when the check finishes, including any agent review, but join history only 24 hours after the charge. Otherwise the first small purchase in a run of fraud would make the next ones look normal; a test caught this. Review and flagged charges stay `pending` and out of history. Clearing a flag posts the charge and it joins history at once.

## 7. Agentic AI flow

Code calculates scores. Agents investigate and explain. This keeps results repeatable and auditable.

1. **Score (code):** section 6.
2. **Investigator agent (Claude with tools):** chooses which history to look at and tests innocent explanations, such as a trip already under way. Returns a proposed adjustment, reason codes and an analyst summary.
3. **Limits (code):** adjustment capped at +/-10 points and must cite signals that exist. It cannot lower the score when F3 or F8 fired or when the rules flagged the charge: **agents can add a flag but only an analyst can clear one.** Risk and band are recalculated. Base and final scores are both stored. If an analyst decides while the agents work, the scores stay as the analyst saw them.
4. **Explainer (Claude, one call):** writes the cardholder text. It receives only fraud and tip facts, never risk, so it cannot leak what it does not have. Code then rejects text with links, email addresses, phone numbers, signal codes or the words "bank risk", and the page uses its own sentences instead.

**Investigator tools, all read-only:** `get_spending_baseline`, `get_recent_transactions`, `get_merchant_history`, `get_location_history`, `get_tip_history`, `get_prior_flags`. The server fixes the user ID for each run. The model cannot supply one.

**When it runs:** every charge entered in the form that has at least one signal. Without one there is nothing to investigate, so ordinary charges are instant and free. For CSV files, only pending rows scoring 30 or more, up to 20 per file. Other rows use template text.

**Limits:** 6 tool rounds, 45 seconds, 50 runs per user per day, 200 in total per day. If a limit, timeout, refusal or invalid output occurs, keep the rule-based result with template text and record `agent_status = fallback`.

**Queue:** the `agent_jobs` table in PostgreSQL, read by `python -m fraud_app.worker`. Charges from the form go before CSV rows. A job is saved together with its charge, so none is lost, and one whose worker dies is taken again after 3 minutes, twice at most. SQS was dropped: it would add a second place to keep in step with the database and bring nothing at this size.

**Setting `AGENTS`:** `off`, `stand-in` (a script without AI, free, the default on a development computer and in the browser test) or `bedrock`. The stand-in says what it is and never changes a score. Only the worker gets the Bedrock key.

**Test set:** `make agent-check` runs the demo charges, a trip under way and a merchant name with hidden instructions, and shows what the agents say, the time and the cost. Run it before changing the model, `AGENT_EFFORT` or the instructions in `agent/flow.py`.

**First live result (2027-01-02, Sonnet 4.6, effort medium):** 7 charges, no failures, 5.9 to 10.7 seconds each, $0.22 in total. Every proposed adjustment was in the expected range, and the hidden instructions were ignored and reported. One fault: the analyst note gave the wrong time between two cities, fixed since. The fix still needs a live run.

**Safety:** merchant names and CSV text are untrusted data. They go in as labelled data, output must match a schema, and the page renders it as plain text.

**Implementation notes, checked 2026-12-31**
- Use the Anthropic Python SDK's `AnthropicBedrock` client. Opus 5.6 is on the `bedrock-runtime` endpoint ([docs](https://platform.claude.com/docs/en/build-with-claude/claude-on-amazon-bedrock-legacy)). Read current docs before writing this code.
- Opus 5.6 needs the account's Bedrock [data retention mode](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html) set to `aws_review` in us-east-1: AWS keeps prompts and answers for up to 30 days and may review them. Otherwise Bedrock rejects requests. This is acceptable because all data is made up.
- An answer that never matches the schema is a 400 error on Bedrock. It is treated like any other failure.
- First use of Anthropic models needs a one-time use case form in the Bedrock console.
- Opus 5.6 does not accept forced tool choice or disabled thinking. Append to the conversation; do not edit earlier turns.
- `AGENT_MODEL` sets the model. `agent/models.py` holds what differs: Haiku 4.5 takes no effort setting, Haiku 4.5 and Sonnet 4.6 need the older Bedrock API version, and each has its price. Its prices are for `us.` models.
- "Not available for this account" is a 403 from AWS about the account, not the key or the code. The first live run got it for Opus 5.6 on 2026-12-31. The owner believes the account has Claude 4.6 and older.
- Times from different cities carry different UTC offsets, and the model subtracted the clock times (100 minutes instead of 40). Lookups now give the time before the charge as `before_this_charge`. Give the model any figure that code can work out.
- Keep the model ID in configuration. Compare models with a labelled test set before changing it.

## 8. Usernames: is a bloom filter needed?

**No for version 1 (Default).** A bloom filter can say "definitely not taken" or "possibly taken". A "possibly" still needs a real lookup, and two people submitting the same name together can both pass it. Something else must enforce uniqueness, and Cognito already does, returning `UsernameExistsException`. Bloom filters pay off when lookups are expensive across very large sets of names.

- Rules: 3-20 characters; lowercase letters, digits, dot, underscore. `Maya` and `maya` are the same name.
- Set the Cognito pool to case-insensitive when creating it, because this cannot be changed later.
- The form checks availability after a pause in typing, limited per IP address because it reveals which names exist. The final answer comes from the sign-up call.
- `users` also has a unique index. Its row is created at first sign-in, keyed by the Cognito ID, so an abandoned sign-up leaves nothing behind.
- Optional learning exercise after launch: a bloom filter in front of the availability check, never as the final authority.

## 9. Is a cache needed?

**Not for speed at this size. Yes for sessions,** because any instance in the group can receive the next request.

| Use | In v1 | Notes |
|---|---|---|
| Sign-in sessions | Yes | Main reason. Expire after 30 idle minutes, 8 hours at most |
| Rate limits and daily agent caps | Yes | Must be counted across all instances |
| Idempotency keys | No | The unique `dedupe_key` in PostgreSQL does this and cannot expire |
| Spending baseline per user | No | Reading the history takes milliseconds at this size. Add only if measured to be slow |
| Recent-purchase counters | No | An indexed query is fast enough and always correct |
| Exchange rates | No | Fixed table in the repository for the demo |

If Valkey is lost, users sign in again. No permanent data lives only in the cache.

## 10. Data model

| Table | Main columns |
|---|---|
| `users` | id, cognito_sub (unique), username (unique), role, display_name, home_country, home_city, home_currency, time_zone |
| `transactions` | id, user_id, occurred_at (UTC), local_offset, merchant_name, merchant_category, purchase_minor, tip_minor, service_charge_included, currency, total_usd, country, city, lat, lon, entry_method, status, source (form, csv, seed), import_id, dedupe_key |
| `assessments` | id, transaction_id, base_fraud, agent_adjustment, final_fraud, fraud_band, confidence, tip_result, cardholder_text, rules_version, agent_status |
| `bank_risk` | assessment_id, risk_score, risk_parts |
| `assessment_signals` | assessment_id, code, points, evidence |
| `flags` | id, transaction_id, trigger (fraud, risk, both), reason_codes, state (open, cleared, confirmed) |
| `flag_reviews` | flag_id, reviewer, decision, note, time. Analysts only, one row per decision, so earlier decisions are kept |
| `imports` | id, user_id, state, csv_text, summary, row_errors |
| `agent_jobs` | assessment_id, user_id, urgent, queued_at, claimed_at, attempts. One row per charge that waits |
| `agent_runs` | id, assessment_id, model, outcome, summary, proposed adjustment, steps, tokens, duration. Analysts only |
| `audit_log` | time, actor, action, target |

- The analyst's summary is in `agent_runs`, not `bank_risk`, because cardholders can read `bank_risk` in demo mode.
- `imports` holds the uploaded text only between preview and confirm. Files are at most 5 MB and are parsed in the API, so uploads need neither S3 nor the worker.
- `local_accounts` exists only on a development computer (section 11).
- `flags.trigger` shows whether risk caused a flag, so the API must leave it out of cardholder answers when `DEMO_SHOW_RISK` is off.
- Tables are created by numbered SQL files in `backend/fraud_app/db/migrations/`, each run once. Never edit one that has been released; add a new one.
- Money is stored as whole minor units with its currency. Some currencies have 0 or 3 decimals, so never assume 2.
- Unique on (user_id, dedupe_key). Index on (user_id, occurred_at).
- Risk is in its own table so access can be blocked separately.
- **Row-level security:** cardholders reach only their own rows, analysts read all. The API sets the user for each database transaction and connects as a role that does not own the tables.

## 11. API

| Method and path | Purpose | Who |
|---|---|---|
| `POST /api/auth/signup`, `/confirm`, `/login`, `/logout`, `/forgot`, `/reset` | Accounts | Public |
| `GET /api/auth/username-available` | Live check, rate limited | Public |
| `GET /api/me` | Current user and role | Signed in |
| `PUT /api/me/home` | Home city and currency, asked after the first sign-in. Needed before a charge or upload | Cardholder |
| `GET /api/reference` | Categories, currencies and cities for the form | Signed in |
| `POST /api/tips/check` | Checks a tip while it is typed. Saves nothing | Cardholder |
| `POST /api/charges` | Submit a charge, returns rule-based result | Cardholder |
| `GET /api/assessments/{id}` | Poll for the final result | Owner, analyst |
| `GET /api/transactions` | List and filter | Owner, analyst |
| `GET /api/transactions/export` | CSV download | Owner, analyst |
| `POST /api/imports`, `GET /api/imports/{id}`, `POST /api/imports/{id}/confirm` | CSV upload, preview, confirm. The request body is the file itself | Cardholder |
| `GET /api/imports/{id}/errors`, `GET /api/imports/sample` | Rejected rows with reasons, sample file | Cardholder |
| `GET /api/analyst/flags`, `GET /api/analyst/flags/{id}`, `POST /api/analyst/flags/{id}/decision` | Queue, case detail and decision | Analyst |
| `GET /healthz` | Load balancer check | Internal |

Asking for someone else's record returns 404, not 403, so IDs cannot be probed. Analyst pages also return 404 to cardholders.

- **Charges** need an `Idempotency-Key` header. Amounts are text, such as `"45.00"`.
- **Errors** have `detail`: a sentence, or `{field, message}`, or a list of those. They never repeat what was typed.
- **Sign-in service:** the API talks to a small interface, `auth/identity.py`. On a development computer `auth/local.py` keeps accounts in PostgreSQL and writes emailed codes to the API log (`make logs`). `auth/cognito.py` is for AWS, where the API refuses to start without its Cognito settings and the origin secret. Mock people have no email address in Cognito, so they cannot reset passwords.
- **Limits:** sign-in 5 tries per username and address, 30 per address and 50 per username in 15 minutes; 5 code guesses in 15 minutes; 10 sign-ups an hour per address; 30 charges a minute and 20 uploads an hour per person.

## 12. Security

**Network.** Only the NAT gateway sits in public subnets. Load balancer and instances are in private subnets; database and cache are in isolated subnets with no internet route.

| Security group | Accepts |
|---|---|
| VPC link | Nothing inbound; sends only to the load balancer |
| Load balancer | From the VPC link group only |
| API instances | App port from the load balancer group only |
| Setup task | Nothing inbound |
| Workers | Nothing inbound |
| PostgreSQL | 5432 from the API, worker and setup groups only |
| Valkey | 6379 from the API and worker groups only, encrypted |

**IAM: one role per component**

| Role | Allowed | Not allowed |
|---|---|---|
| API | Our Cognito pool, its own secrets, its own log | Bedrock, the database owner's password |
| Worker | Invoke the one model, report the queue length, its own secrets, its own log | Cognito, the database owner's password |
| Setup task | The database owner's password, create the mock accounts | Bedrock |
| Deploy (GitHub Actions) | Push images, start instance refresh, publish pages to S3 and clear the CloudFront cache; short-lived OIDC access, limited to our repository | Stored access keys |
| Wake and sleep (GitHub Actions) | Create and delete the `runtime` stack; OIDC, main branch only | `base` stack, data in S3 |

**Application**
- Session cookie holds a random ID only: `HttpOnly`, `Secure`, `SameSite=Lax`, new ID after sign-in. State-changing requests also check the `Origin` header.
- Role comes from our database and is checked on the server for every request. Sign-up can only create cardholders.
- Five failed sign-ins in 15 minutes blocks that username from that address until the time is up. A password reset ends every session.
- Encryption at rest on RDS, S3, Valkey and disks; TLS for every connection, also between the load balancer and the servers. S3 blocks public access.
- Secrets are in Systems Manager Parameter Store, which is free, unlike Secrets Manager. `/fraud/app`, `/fraud/api` and `/fraud/setup` are read by different roles.
- AWS's ready-made Session Manager policy can read every parameter, so our roles list the few permissions they need instead.
- No SSH. Administration uses Systems Manager Session Manager. Instances require IMDSv2.
- Logs never contain passwords, session IDs, CSV contents or full prompts.

**Because the repository is public**
- GitHub Actions logs are public too. Mask account IDs and role names, and never print Terraform plans, outputs or secrets.
- Workflows that can reach AWS run only from `main` when the owner starts them, never for pull requests.
- Terraform reads the domain and other private values from ignored `.tfvars` files or GitHub secrets.
- Turn on GitHub secret scanning with push protection. Pin workflow actions to exact commits.

## 13. Mock data

Five made-up cardholders, generated by a script with a fixed random seed so the demo is repeatable. Four have about 6 months and 250 transactions. On AWS each has a random password, kept in Parameter Store as `/fraud/setup/demo-passwords`, never committed.

| Username | Profile | Demo charge | Expected result |
|---|---|---|---|
| `maya.r` | Chicago teacher, steady small purchases, uses chip | $2,400 electronics, swiped in Miami, 40 minutes after a Chicago purchase | Fraud High, risk High, flagged: F1, F3, F4, F5, F7 |
| `devon.k` | Consultant who travels abroad often | Tokyo hotel at a normal price, first time in Japan | Fraud Low: the false-alarm test |
| `priya.s` | Austin, eats out, tips about 18% | $90 tip on a $45 bill | Fraud Low, tip "Likely a mistake" |
| `luis.m` | Miami, mostly online | $1 test charge, then several large purchases within 30 minutes | Fraud High, flagged: F1, F2, F7, F8 |
| `hana.o` | Seattle, new account, 8 transactions | $600 electronics | Low confidence, band Review |

Sixth login: `analyst.demo`, for the review pages. It has no transactions of its own. The expected results become automated tests. They also become the first cases in the agent test set.

## 14. Operations, cost and build plan

**Scaling.** API group: minimum 2, maximum 4, targeting 50% CPU. Worker group: minimum 1, maximum 2, by queue length. Launch templates; new versions roll out by instance refresh.

### Suspending the app (Agreed goal, Default method)

AWS has no single pause button. Instances can go to zero and the database can stop, but the NAT gateway, load balancer and cache charge by the hour until deleted. A stopped RDS database also restarts by itself after 7 days ([docs](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_StopInstance.html)). So "sleep" saves the data and deletes the hourly parts, and "wake" recreates them.

| State | Estimated cost |
|---|---|
| Awake | about $0.16 an hour, plus AI use |
| Asleep by delete and recreate (**Default**) | about $2.50 a month |
| Only stopping instances and database (rejected) | about $67 a month |
| Never suspended | about $120 a month, plus AI use |

Example: awake 20 hours in a month costs about $3.30 + $2.50, plus AI use.

- **`base` stack, always there:** Route 53 zone, certificate, CloudFront, S3 pages, VPC, security groups, API Gateway, VPC link, Cognito, image registry, secrets, roles, alerts, database snapshot. Almost no idle cost. AWS's price page lists no charge for this kind of VPC link; check the first bill.
- **`runtime` stack, only while awake:** NAT gateway, load balancer, instances, database, cache.
- **Sleep:** stop the servers, snapshot the database, confirm the snapshot finished, then delete `runtime`. Keep the last two snapshots. If the snapshot fails, stop and delete nothing.
- **Wake:** create `runtime` from the latest snapshot, run the setup task (tables, mock people, their sign-ins), then check that the demo answers at its own address. Waiting agent reviews go on. Accounts, uploads and results are kept; users sign in again. Guess: 15-25 minutes, so wake it well before a demo. Measure at the first wake.
- **Deploy:** a third button publishes the image and the pages, asleep or awake. It must run once before the first wake.
- **Control:** two GitHub Actions buttons, "Wake" and "Sleep", that only the owner runs. The steps are in `infra/wake.sh` and `infra/sleep.sh`. There is no public wake button, because strangers could then spend money.
- **Safety net:** it sleeps automatically 4 hours after waking, checked hourly. Running Wake again gives it more time. GitHub turns off timed workflows after 60 quiet days, so Wake turns the check back on. Budget alerts at $10 and $25 cover the case where that fails.
- Most development runs on the Mac in Docker at no AWS cost, apart from optional Bedrock calls.

**Awake cost detail.** Estimate for us-east-1 at 730 hours, from list prices looked up 2026-12-29, except storage and secrets, which are from memory. Recheck in the AWS calculator before stage 5.

| Item | Per month if never suspended |
|---|---|
| NAT gateway (one) and its address | $37 |
| 3 x t4g.small instances | $37 |
| Load balancer | $16 + usage |
| RDS db.t4g.micro, single zone | $12 + $2 storage |
| Valkey cache.t4g.micro | $9 |
| Disks, secrets, images, hosted zone | $7 |
| API Gateway | $1 per million requests |

- **AI:** about $0.03 per checked charge with a signal, measured with Sonnet 4.6 on 2027-01-02 ($0.017 to $0.042, average 7,300 input and 410 output tokens). At the limit of 200 a day that is about $6, or $8 if all were the costliest kind.
- One NAT gateway and a single-zone database are demo savings. A bank would use two of each.

**Agents on AWS:** the GitHub variable `AGENTS` is `stand-in` until the owner sets it to `bedrock`. The model is `agent_model` in `infra/base`, and the worker role may call only that one.

**Repository layout:** `frontend/`, `backend/fraud_app/` (`api/`, `worker/`, `scoring/`, `agent/`, `db/`, `seed/`), `backend/tests/`, `docs/`, `infra/base/`, `infra/runtime/`, `.github/workflows/`, `CLAUDE.md`.

**Build stages**

| Stage | Result | Done when |
|---|---|---|
| 0 (**built**, runs on the Mac) | Repository, tools, local Docker Compose | One command starts app, PostgreSQL and Valkey on the Mac |
| 1 (**built**) | Scoring rules, database, mock data | All five demo charges give the expected results, with no AI |
| 2 (**built**) | API and sign-in | User A cannot read user B's data in tests at API and database level |
| 3 (**built**) | Front end | All screens and states work locally, including CSV both ways |
| 4 (**built**, live check passed) | Agent flow | Limits, fallback and prompt-injection tests pass; cost measured |
| 5 (**code written**, waits for the owner's AWS steps) | AWS infrastructure and domain | App works at its own name over HTTPS; `www` redirects; direct calls that skip CloudFront are refused |
| 6 | Release checks | Replacing an instance keeps users signed in; sleep then wake keeps all data; automatic sleep works |

**Commands:** `make up`, `make test`, `make down`, `make reset`, `make calibrate`, `make agent-check`. `make up` also creates the tables and mock data, dated yesterday; `make reset` first to refresh the dates. Run `make test` before every commit. Python packages are managed with `uv`, front end packages with `npm`, and both lock files are committed.

**Tests:** rule unit tests, access tests between users and roles, CSV edge cases, a browser test of the main flow on desktop and phone sizes (`frontend/e2e/`, `npm run e2e` with the app running, and on every pull request), and an agent test set.

**Monitoring:** CloudWatch logs and alarms for errors, unhealthy instances and agent fallbacks, sent by email.

### Known hiccups to avoid
- On a Mac, `docker` can be installed without the Compose plugin, which shows as "unknown flag: --volumes". The Makefile checks for this and the README has the fix.
- In the existing AWS account, test Bedrock access to the chosen model early. If the account is on the newer free plan, it is suspended when its credit or 6 months runs out.
- The Bedrock use case form, data retention and key steps are in the README, under "Use the real AI agents".
- Start the domain steps in section 3 early in stage 5. DNS changes can take from minutes to 48 hours to be seen everywhere.
- `/healthz` must not check the database, or a brief database problem makes the group replace every healthy instance.
- Containers may fail to get IAM credentials with IMDSv2 unless the hop limit is 2.
- GitHub names new repositories by number as well when it signs in to AWS: `repo:OWNER@ID/REPO@ID:ref:...` ([docs](https://docs.github.com/en/actions/reference/security/oidc)). This repository is new enough, so the older form would be refused.
- API Gateway's VPC link does not work in zone `use1-az3`, so the zones are fixed in `infra/base/network.tf`.
- On RDS the owner is not a superuser. The tests were also run with such an owner.
- `infra/*/.terraform.lock.hcl` lists checksums for every platform. After raising a provider version, run `terraform providers lock -platform=darwin_arm64 -platform=linux_amd64`.
- The permissions for Wake and Sleep could not be tested without AWS. If the first run is refused, add the named permission in `infra/base/github.tf`.
- Cognito's built-in email has a low daily limit. Mock users have fake addresses, so they skip email verification and cannot reset passwords.
- Store the time zone offset, or "unusual hour" is judged in UTC.
- The city list must be bundled with attribution (GeoNames), so no outside lookup is needed.
- Terraform state holds secrets. Keep it in a private encrypted bucket, never in GitHub.

## 15. Open questions

None.

Items marked Default can still be changed, most of all the points in section 6.

## 16. Decision log

| Date | Decision | Status |
|---|---|---|
| 2026-12-29 | Scope in section 1, from the owner's first message | Agreed |
| 2026-12-29 | Plan everything before implementation; keep and update this file with every request | Agreed |
| 2026-12-29 | Fraud, risk and tip are separate results; risk hidden by the server except in demo mode | Default |
| 2026-12-29 | Code scores, agents investigate and explain, adjustment capped at 10 points | Default |
| 2026-12-29 | Cognito enforces unique usernames; no bloom filter in version 1 | Default |
| 2026-12-29 | Valkey for sessions, rate limits, idempotency and baselines | Default |
| 2026-12-29 | Separate worker group and queue added to the original design | Default |
| 2026-12-29 | CSV `status` column separates history from charges to check | Default |
| 2026-12-29 | No domain (replaced 2026-12-31); use their existing AWS account (answers old Q2 and Q3) | Agreed |
| 2026-12-29 | Suspend the app when not in use (answers old Q4) | Agreed |
| 2026-12-29 | Suspend by snapshot, delete and recreate, with automatic sleep after 4 hours | Default |
| 2026-12-29 | The owner asked why a free AWS address cannot be used. It can: CloudFront added to the options and now recommended over Vercel | Default, Q2 |
| 2026-12-29 | API Gateway in front of an internal load balancer, so the address survives sleep and wake (Route 53 was paused here; restored 2026-12-31) | Default |
| 2026-12-31 | The owner has a domain. This replaces "no domain" and closes the Vercel, free address or bought domain question | Agreed |
| 2026-12-31 | Everything on AWS, Route 53 back in the design | Agreed |
| 2026-12-31 | The domain is unused except for forwarding (answers Q2). The app uses the whole domain, so the forwarding stops | Domain agreed; whole-domain use is Default |
| 2026-12-31 | Add an analyst login and review pages (answers Q1) | Agreed |
| 2026-12-31 | Analyst can clear or confirm with a note, but cannot change transactions | Default |
| 2026-12-31 | Python, React and Terraform; repository `card-fraud-and-risk`; Apple silicon Mac (answers Q5-Q7) | Agreed |
| 2026-12-31 | The owner asked how the points compare with industry. Comparison and a calibration step added; first online purchase 5 to 10 points, usual tip 18% to 19% | Default |
| 2026-12-31 | Architecture and charge flow drawn as a page | Agreed |
| 2026-12-31 | Repository is public (replaces private). Plan approved; build started | Agreed |
| 2026-12-31 | Name, domain and registrar kept out of the public files, in `CLAUDE.local.md` | Default |
| 2026-12-31 | High band and fraud flag moved from 70 to 60 after calibration; the risk flag stays at 70 | Default |
| 2026-12-31 | Service charge is a yes or no, not an amount; cleared flags do not raise risk; analyst notes in their own table; Low charges post by themselves | Default |
| 2026-12-31 | The coordinator chose one pull request per stage; the owner merges | Default |
| 2026-12-31 | Checked charges join history after 24 hours; at most 50 pending rows per file; no cached baselines or idempotency keys | Default |
| 2026-12-31 | Local accounts for development; Cognito version moved to stage 5; home city is asked after the first sign-in | Default |
| 2026-12-31 | The app starts and opens on the owner's Mac | Confirmed by the owner |
| 2026-12-31 | Every pull request goes straight to `main`. Stacked ones merged into each other, so stages 1 and 2 needed one more | Default |
| 2026-12-31 | Tip warning while typing, through its own API call, so the mistake is caught before paying | Default |
| 2026-12-31 | Agents can never remove a flag, and run only on charges with at least one signal | Default |
| 2026-12-31 | PostgreSQL is the queue for agent work for now; SQS is decided in stage 5 | Default |
| 2026-12-31 | A free stand-in without AI is the local default, so the app runs without AWS | Default |
| 2026-12-31 | The agents' model is a setting, because AWS refused Opus 5.6 for the account. Opus 5.6 stayed the default until 2027-01-02 | Default |
| 2027-01-01 | No SQS and no uploads bucket: PostgreSQL already does both jobs | Default |
| 2027-01-01 | Parameter Store for secrets, and a one-time setup task that alone gets the database owner's password | Default |
| 2027-01-01 | On AWS the agents start as the free stand-in until a live check has passed | Default |
| 2027-01-02 | Claude Sonnet 4.6 is the default model, because it passed the live check on the owner's account (answers Q8) | Default |
| 2027-01-02 | Lookups give the agents the time between charges, so they do not work it out | Default |
