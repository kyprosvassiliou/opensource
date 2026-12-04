"""Cyprus Article 20E crypto tax engine."""
from decimal import Decimal

ARTICLE_20E_RATE = Decimal("0.08")
TAX_TIMEZONE = "Europe/Nicosia"

#: Article 20E was inserted by the Income Tax (Amending) (No. 4) Law of 2025
#: and applies to disposals from this year onward.  Earlier years fell under a
#: different regime entirely, so the engine refuses to price them.
FIRST_ARTICLE_20E_YEAR = 2026
