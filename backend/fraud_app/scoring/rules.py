"""Every number the scoring uses, in one place.

These are demo values chosen for this project, not industry figures. Change RULES_VERSION
whenever a number changes, because each saved assessment records the version it used.
"""

RULES_VERSION = "1.0"

# F1: purchase far above this person's normal. (deviations, points), highest first.
AMOUNT_STEPS = ((5.0, 30), (3.5, 20), (2.5, 10))
AMOUNT_MIN_IN_CATEGORY = 5
AMOUNT_MIN_OVERALL = 10
AMOUNT_MIN_SPREAD = 0.25  # on the log scale; stops identical past amounts dividing by zero

# F2: many purchases in a short time.
LARGE_PERCENTILE = 90
BURST_LARGE_COUNT, BURST_LARGE_MINUTES, BURST_LARGE_POINTS = 3, 60, 25
BURST_ANY_COUNT, BURST_ANY_MINUTES, BURST_ANY_POINTS = 5, 10, 15

# F3: impossible travel.
TRAVEL_MIN_KM, TRAVEL_MAX_KMH, TRAVEL_POINTS = 300, 900, 35

# F4: new place.
NEW_COUNTRY_POINTS, NEW_CITY_POINTS, NEW_CITY_KM = 15, 8, 300

# F5: how the card was used.
KEYED_POINTS, UNUSUAL_SWIPE_POINTS, FIRST_ONLINE_POINTS = 15, 10, 10
SWIPE_MIN_IN_PERSON, SWIPE_CHIP_SHARE = 5, 0.8
FIRST_ONLINE_MIN_HISTORY = 10

# F6: unusual hour. Needs enough history for an hourly share to mean anything.
HOUR_MIN_HISTORY, HOUR_SHARE, HOUR_POINTS = 50, 0.02, 5

# F7: new merchant in an often-targeted category.
TARGETED_CATEGORIES = frozenset({"electronics", "gift_cards", "money_transfer", "crypto"})
TARGETED_POINTS = 10

# F8: tiny test charge, then a large one.
TEST_CHARGE_MAX_USD, TEST_CHARGE_HOURS, TEST_CHARGE_POINTS = 2, 24, 20

NEW_CURRENCY_POINTS = 5  # F9
REPEAT_MINUTES, REPEAT_POINTS = 10, 10  # F10
TIP_MISTAKE_POINTS = 5  # F11

# Bands and confidence.
REVIEW_FROM, HIGH_FROM = 30, 60
CONFIDENCE_MEDIUM_FROM, CONFIDENCE_HIGH_FROM = 10, 50
LOW_CONFIDENCE_REVIEW_USD = 500

# Bank risk.
RISK_FRAUD_PERCENT = 60
EXPOSURE_STEPS = ((5000, 20), (2000, 15), (500, 10), (100, 5))
RISK_ENTRY_POINTS = {"chip": 0, "contactless": 0, "online": 5, "swipe": 10, "keyed": 10}
PRIOR_FLAG_DAYS = 90
PRIOR_FLAG_POINTS = (0, 5, 10)  # none, one, two or more

# A charge is flagged when either score reaches its cutoff.
FLAG_FRAUD_FROM, FLAG_RISK_FROM = HIGH_FROM, 70

# Tips.
TIP_SMALL_USD = 5
TIP_MISTAKE_PERCENT, TIP_MISTAKE_TIMES_USUAL = 50, 10
TIP_WITH_SERVICE_PERCENT = 10
TIP_HIGH_PERCENT, TIP_HIGH_OVER_USUAL = 25, 10
TIP_DEFAULT_PERCENT, TIP_MIN_HISTORY = 19.0, 3
