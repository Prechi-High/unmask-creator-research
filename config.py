"""Central configuration for the Unmask creator research pipeline."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
CACHE_DIR = DATA_DIR / "cache"
EXPORT_DIR = DATA_DIR / "exports"
LOG_DIR = BASE_DIR / "logs"

DB_PATH = DATA_DIR / "unmask_creators.db"
REVIEW_QUEUE_PATH = EXPORT_DIR / "review_queue.csv"
TEST_HANDLES_PATH = BASE_DIR / "inputs" / "test_handles.csv"

PLATFORMS = ("tiktok", "instagram")
POST_LIMIT = 30
MIN_POSTS_FOR_QUALIFICATION = 5

# Production batch target: only creators with at least 2,000 followers are eligible.
MIN_FOLLOWERS = 2_000
TARGET_CREATOR_EMAILS = 500
DISCOVERY_POOL_TARGET = 2_500
REQUIRE_PUBLIC_EMAIL_FOR_FINAL = True

# Safety switch: HasData is preserved as a future adapter but stays OFF by default.
ENABLE_HASDATA = False

REQUEST_DELAY_MIN = 2.0
REQUEST_DELAY_MAX = 5.0
CACHE_TTL_SECONDS = 60 * 60 * 24

NIGERIAN_CITIES = (
    "lagos", "abuja", "port harcourt", "ibadan", "benin city",
    "enugu", "kaduna", "ilorin", "abeokuta", "jos", "calabar",
    "warri", "uyo", "owerri", "akure", "asaba", "zaria",
)
NIGERIAN_HASHTAGS = (
    "nigeria", "nigerian", "nigeriabeauty", "nigerianskincare",
    "lagosbeauty", "lagosskincare", "abuja", "lagos",
)
SKINCARE_KEYWORDS = (
    "skincare", "skin care", "beauty", "grwm", "get ready with me",
    "product review", "product testing", "routine", "serum", "cleanser",
    "moisturizer", "moisturiser", "sunscreen", "spf", "acne", "glow",
    "hyperpigmentation", "dark spots", "body care", "bodycare",
    "haircare", "makeup", "cosmetics",
)
PRODUCT_CONTENT_KEYWORDS = (
    "review", "tested", "testing", "try on", "first impression",
    "unboxing", "routine", "favorites", "favourites", "repurchase",
    "worth it", "dupe", "ingredient", "results",
)
BUSINESS_KEYWORDS = (
    "shop", "store", "vendor", "wholesale", "retail", "clinic", "spa",
    "salon", "brand", "cosmetics company", "training", "academy",
    "distributor", "manufacturer", "supplier", "skincare business",
)
REJECT_KEYWORDS = (
    "clinic", "hospital", "pharmacy", "spa", "salon", "store", "shop",
    "vendor", "academy", "training school",
)

# Thresholds are intentionally conservative for the first 20-creator test.
MIN_SCORE_A = 26
MIN_SCORE_B = 20

CLASSIFIER_VERSION = "1.3.0"
