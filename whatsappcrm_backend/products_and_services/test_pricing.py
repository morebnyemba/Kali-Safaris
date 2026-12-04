"""
Website checkout and WhatsApp charge the same price (products_and_services.pricing):
the seasonal price covering the cruise date, its child price for under-12s,
and the cruise's minimum charge.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase

from cbz_integration.views import PricingError, _resolve_or_create_booking
from conversations.models import Contact
from flows.actions import price_booking_by_age
from products_and_services.models import SeasonalTourPrice, Tour
from products_and_services.pricing import is_child, prices_on, quote


def _traveler(name, age):
    return {'name': name, 'age': age, 'nationality': 'Zimbabwean', 'gender': 'Female',
            'id_number': f'ID-{name}' if age >= 12 else '', 'type': 'adult'}


class SharedPricingTests(TestCase):
    def setUp(self):
        self.tour = Tour.objects.create(name='Priced Cruise', base_price=Decimal('40.00'), is_active=True)
        self.cruise_day = date.today() + timedelta(days=40)
        SeasonalTourPrice.objects.create(tour=self.tour, start_date=self.cruise_day - timedelta(days=3),
                                         end_date=self.cruise_day + timedelta(days=3),
                                         price_per_adult=Decimal('60.00'), price_per_child=Decimal('25.00'))
        self.contact = Contact.objects.create(whatsapp_id='263770000071', name='Price Test')

    def _checkout(self, ages, amount, day=None):
        travelers = [_traveler(f'T{i}', age) for i, age in enumerate(ages)]
        payload = {'booking_details': {
            'tour_name': 'Priced Cruise', 'selected_date': (day or self.cruise_day).isoformat(),
            'number_of_people': len(ages),
            'customer': {'full_name': 'Ann Moyo', 'email': 'ann@example.com', 'phone': '0771234567'},
            'travelers': travelers,
        }}
        return _resolve_or_create_booking(payload, Decimal(amount))

    def test_is_child(self):
        self.assertTrue(is_child({'age': 11}))
        self.assertFalse(is_child({'age': '12'}))
        self.assertTrue(is_child({'age': '', 'type': 'child'}))
        self.assertFalse(is_child({'age': 30, 'type': 'child'}))  # the age wins

    def test_website_charges_the_cruise_dates_season_with_child_price(self):
        with self.assertRaises(PricingError) as ctx:
            self._checkout([35, 33, 7], '120.00')  # today's base price: no longer accepted
        self.assertIn('$145.00', str(ctx.exception))
        booking, _ = self._checkout([35, 33, 7], '145.00')  # 2 × 60 + 1 × 25
        self.assertEqual((booking.number_of_adults, booking.number_of_children), (2, 1))
        self.assertEqual(booking.total_amount, Decimal('145.00'))

    def test_website_outside_the_season_uses_base_price(self):
        booking, _ = self._checkout([35, 7], '80.00', day=self.cruise_day + timedelta(days=20))
        self.assertEqual(booking.total_amount, Decimal('80.00'))

    def test_website_and_whatsapp_agree(self):
        ages = [35, 9, 4]
        web, _ = self._checkout(ages, '110.00')
        ctx = {'travelers_valid': 'yes', 'travelers_details': [{'name': 'x', 'age': str(a)} for a in ages]}
        wa = price_booking_by_age(self.contact, ctx, {'tour_id': self.tour.pk, 'start_date': self.cruise_day.isoformat()})
        self.assertEqual(Decimal(wa['total_cost']), web.total_amount)
        self.assertEqual(quote(self.tour, self.cruise_day, ctx['travelers_details']).total, Decimal('110.00'))

    def test_overlapping_seasons_use_the_latest_starting(self):
        SeasonalTourPrice.objects.create(tour=self.tour, start_date=self.cruise_day, end_date=self.cruise_day,
                                         price_per_adult=Decimal('90.00'))
        prices = prices_on(self.tour, self.cruise_day)
        self.assertEqual((prices.adult, prices.child, prices.seasonal), (Decimal('90.00'), Decimal('90.00'), True))

    def test_price_endpoint(self):
        url = f'/crm-api/tours/{self.tour.pk}/price/'
        data = self.client.get(url, {'date': self.cruise_day.isoformat()}, HTTP_HOST='localhost').json()
        self.assertEqual((data['price_per_adult'], data['price_per_child'], data['seasonal'], data['child_under_age']),
                         ('60.00', '25.00', True, 12))
        off = self.client.get(url, {'date': (self.cruise_day + timedelta(days=20)).isoformat()}, HTTP_HOST='localhost').json()
        self.assertEqual((off['price_per_adult'], off['price_per_child'], off['seasonal']), ('40.00', '40.00', False))
        self.assertEqual(self.client.get(url, HTTP_HOST='localhost').status_code, 400)
        self.assertEqual(self.client.get('/crm-api/tours/999999/price/', {'date': '2027-01-01'},
                                         HTTP_HOST='localhost').status_code, 404)
