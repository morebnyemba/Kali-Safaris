"""
One price for a booking, on every channel (website checkout, WhatsApp, the
website's live quote): the seasonal price covering the cruise date (else the
base price), that season's child price for travellers under 12, and the
cruise's minimum charge (Tour.min_pax_rule 'charge').
"""
from dataclasses import dataclass
from decimal import Decimal

from .models import Tour, seasonal_price_for

CHILD_UNDER_AGE = 12  # "children (under 12)"


def is_child(traveler) -> bool:
    """Under 12 by age; a traveller without a usable age counts by their stated type."""
    if not isinstance(traveler, dict):
        return False
    age = str(traveler.get('age') if traveler.get('age') is not None else '').strip()
    if age.isdigit():
        return int(age) < CHILD_UNDER_AGE
    return str(traveler.get('type') or '').lower() == 'child'


@dataclass(frozen=True)
class DatePrices:
    adult: Decimal
    child: Decimal  # the adult price when the season sets no child price
    seasonal: bool


def prices_on(tour: Tour, on_date) -> DatePrices:
    season = seasonal_price_for(tour, on_date)
    if season is not None:
        adult = season.price_per_adult
        child = season.price_per_child if season.price_per_child is not None else adult
        return DatePrices(adult, child, True)
    return DatePrices(tour.base_price, tour.base_price, False)


@dataclass(frozen=True)
class Quote:
    prices: DatePrices
    adults: int
    children: int
    topup: int  # extra heads charged at the adult price to reach the minimum
    total: Decimal

    @property
    def charged_pax(self) -> int:
        return self.adults + self.children + self.topup


def quote(tour: Tour, on_date, travelers) -> Quote:
    travelers = travelers if isinstance(travelers, list) else []
    prices = prices_on(tour, on_date)
    children = sum(1 for t in travelers if is_child(t))
    adults = len(travelers) - children
    topup = tour.charged_pax(len(travelers)) - len(travelers)
    total = (prices.adult * (adults + topup) + prices.child * children).quantize(Decimal('0.01'))
    return Quote(prices, adults, children, topup, total)
