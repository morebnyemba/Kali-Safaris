"""
WhatsApp cruise selection mirrors the website's "Choose Your Cruise" step:
every active cruise in one list with today's price, one tap to start the
booking, then a single "how many people" question priced per person.
"""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from conversations.models import Contact
from flows.actions import load_tour_options, price_booking_by_age, select_tour_option
from flows.definitions.booking_flow import BOOKING_FLOW
from flows.definitions.main_menu_flow import MAIN_MENU_FLOW
from flows.definitions.view_available_tours_flow import VIEW_AVAILABLE_TOURS_FLOW
from flows.models import FlowStep
from flows.services import _execute_step_actions
from products_and_services.models import SeasonalTourPrice, Tour


def _step(flow, name):
    return next(s for s in flow['steps'] if s['name'] == name)


def _run(flow, name, contact, context):
    step_def = _step(flow, name)
    step = FlowStep(name=step_def['name'], step_type=step_def['type'], config=step_def['config'])
    return _execute_step_actions(step, contact, context)


class TourSelectionTests(TestCase):
    def setUp(self):
        Tour.objects.all().delete()  # drop the seeded catalogue; see SeededCatalogueTests for that
        self.contact = Contact.objects.create(whatsapp_id='263770000077', name='Pick Test')
        self.sunset = Tour.objects.create(
            name='Sunset Cruise', base_price=Decimal('45.00'), duration_value=2, duration_unit='hours',
            location='Zambezi River', description='Drinks and snacks\r\non the river at golden hour.', is_active=True,
        )
        self.sunrise = Tour.objects.create(name='Sunrise Cruise', base_price=Decimal('39.50'), duration_value=90,
                                           duration_unit='minutes', is_active=True)
        Tour.objects.create(name='Old Trip', base_price=Decimal('10.00'), is_active=False)
        today = timezone.localdate()
        SeasonalTourPrice.objects.create(tour=self.sunset, start_date=today - timedelta(days=1),
                                         end_date=today + timedelta(days=1), price_per_adult=Decimal('55.00'))

    def test_list_has_every_active_tour_with_todays_price(self):
        result = load_tour_options(self.contact, {}, {})
        self.assertTrue(result['tours_available'])
        self.assertEqual(result['tour_rows'], [
            {'id': f'tour_{self.sunrise.pk}', 'title': 'Sunrise Cruise', 'description': 'From $39.50 pp · 90 minutes'},
            {'id': f'tour_{self.sunset.pk}', 'title': 'Sunset Cruise', 'description': 'From $55 pp · 2 hours · Zambezi River'},
        ])

    def test_no_tours(self):
        Tour.objects.update(is_active=False)
        result = load_tour_options(self.contact, {}, {})
        self.assertEqual((result['tour_rows'], result['tours_available']), ([], False))

    def test_choose_step_renders_one_whatsapp_list(self):
        context = load_tour_options(self.contact, {}, {})
        actions, _ = _run(VIEW_AVAILABLE_TOURS_FLOW, 'choose_tour', self.contact, context)
        payload = next(a for a in actions if a.get('type') == 'send_whatsapp_message')['data']
        self.assertEqual(payload['type'], 'list')
        cruises, other = payload['action']['sections']
        self.assertEqual([r['title'] for r in cruises['rows']], ['Sunrise Cruise', 'Sunset Cruise'])
        self.assertEqual([r['id'] for r in other['rows']], ['custom_tour', 'back_to_menu'])  # no paging needed
        self.assertLessEqual(len(cruises['rows']) + len(other['rows']), 10)

    def test_selection_sets_booking_context(self):
        result = select_tour_option(self.contact, {}, {'reply_id': f'tour_{self.sunset.pk}'})
        self.assertTrue(result['tour_valid'])
        self.assertEqual(result['tour_id'], self.sunset.pk)
        self.assertEqual(result['tour_price_from'], '$55')
        self.assertEqual(result['tour_duration_display'], '2 hours')
        self.assertEqual(result['tour_description'], 'Drinks and snacks on the river at golden hour.')

    def test_inactive_or_unknown_choice_is_refused(self):
        old = Tour.objects.get(name='Old Trip')
        for reply in (f'tour_{old.pk}', 'tour_99999', 'hello', ''):
            with self.subTest(reply=reply):
                self.assertEqual(select_tour_option(self.contact, {}, {'reply_id': reply}), {'tour_valid': False})

    def test_main_menu_book_opens_the_cruise_list(self):
        transitions = _step(MAIN_MENU_FLOW, 'show_main_menu')['transitions']
        target = {t['condition_config'].get('value'): t['to_step'] for t in transitions}
        self.assertEqual(target['book_tour'], 'switch_to_view_tours_flow')
        self.assertEqual(target['view_tours'], 'switch_to_view_tours_flow')
        self.assertEqual(_step(MAIN_MENU_FLOW, target['custom_tour'])['config']['target_flow_name'],
                         'custom_tour_confirmation_flow')


class SeededCatalogueTests(TestCase):
    """A catalogue longer than one WhatsApp list pages, and no cruise is lost."""

    def setUp(self):
        self.contact = Contact.objects.create(whatsapp_id='263770000075', name='Page Test')
        Tour.objects.filter(name__startswith='Premium River Cruise').update(is_active=True)
        for n in range(12):  # well past the 10 rows one WhatsApp list can hold
            Tour.objects.create(name=f'Extra Cruise {n}', base_price=Decimal('20.00'), is_active=True)

    def test_pages_cover_every_cruise_within_whatsapp_limits(self):
        active = Tour.objects.filter(is_active=True).count()
        self.assertGreater(active, 10)
        first = load_tour_options(self.contact, {}, {'page': 0})
        pages = first['tour_pages']
        seen = []
        for page in range(pages):
            result = load_tour_options(self.contact, {}, {'page': page})
            rows, extra = result['tour_rows'], result['tour_extra_rows']
            self.assertLessEqual(len(rows) + len(extra), 10)
            self.assertEqual(extra[0]['id'], 'more_tours')
            for row in rows + extra:
                self.assertLessEqual(len(row['title']), 24, row)
                self.assertLessEqual(len(row['description']), 72, row)
            seen += [r['id'] for r in rows]
            if page < pages - 1:
                self.assertEqual(extra[0]['title'], '➡️ More cruises')
        self.assertEqual(len(seen), active)
        self.assertEqual(len(set(seen)), active)
        # Paging past the end wraps round to the first page.
        self.assertEqual(load_tour_options(self.contact, {}, {'page': pages})['tour_rows'], first['tour_rows'])

    def test_long_name_keeps_full_name_in_description(self):
        tour = Tour.objects.get(name__startswith='Premium River Cruise')
        rows = [r for p in range(3) for r in load_tour_options(self.contact, {}, {'page': p})['tour_rows']]
        row = next(r for r in rows if r['id'] == f'tour_{tour.pk}')
        self.assertTrue(row['title'].endswith('…'))
        self.assertTrue(row['description'].startswith('Premium River Cruise (Breakfast'))


class BookingPartySizeTests(TestCase):
    def setUp(self):
        self.contact = Contact.objects.create(whatsapp_id='263770000076', name='Party Test')

    def test_one_people_question_then_date(self):
        ask = _step(BOOKING_FLOW, 'ask_number_of_travelers')
        self.assertEqual(ask['config']['reply_config']['save_to_variable'], 'num_people')
        self.assertEqual(ask['transitions'][0]['to_step'], 'set_party_size')
        _, context = _run(BOOKING_FLOW, 'set_party_size', self.contact, {'num_people': '3'})
        self.assertEqual((int(context['num_adults']), int(context['num_children'])), (3, 0))
        # Below the cruise's minimum group size it asks again; otherwise on to the date.
        self.assertEqual([t['to_step'] for t in _step(BOOKING_FLOW, 'set_party_size')['transitions']],
                         ['ask_party_below_minimum', 'query_date_picker_whatsapp_flow'])

    def test_picked_date_skips_the_confirmation(self):
        self.assertEqual(_step(BOOKING_FLOW, 'process_date_selection')['transitions'][0]['to_step'],
                         'load_departure_slots')

    def test_traveler_type_follows_age(self):
        for age, expected in (('8', 'child'), ('12', 'adult'), ('40', 'adult'), ('', 'adult')):
            with self.subTest(age=age):
                _, context = _run(BOOKING_FLOW, 'add_traveler_to_list', self.contact, {
                    'travelers_details': [], 'traveler_index': 1, 'adult_index': 1, 'child_index': 1,
                    'num_adults': 2, 'num_children': 0, 'current_traveler_name': 'Ann', 'current_traveler_age': age,
                })
                self.assertEqual(context['travelers_details'][-1]['type'], expected)

    def _text(self, name, context):
        actions, _ = _run(BOOKING_FLOW, name, self.contact, context)
        data = next(a for a in actions if a.get('type') == 'send_whatsapp_message')['data']
        return data['body'] if 'body' in data and isinstance(data['body'], str) else data['body']['text']

    def test_messages_read_per_person(self):
        intro = self._text('ask_number_of_travelers', {
            'tour_name': 'Sunset Cruise', 'tour_duration_display': '2 hours', 'tour_price_from': '$55',
            'tour_description': 'Golden hour on the Zambezi.'})
        self.assertIn('*Sunset Cruise* · 2 hours · from $55 per person', intro)
        self.assertIn('Golden hour on the Zambezi.', intro)
        self.assertIn('How many people', intro)
        # Entered without the list's extras (older sessions): still reads cleanly.
        self.assertIn('*Sunset Cruise*\n\nHow many people', self._text('ask_number_of_travelers', {'tour_name': 'Sunset Cruise'}))

        same_day = self._text('confirm_selected_dates', {'tour_name': 'Sunset Cruise', 'start_date': '2026-12-25',
                                                         'end_date': '2026-12-25', 'tour_duration_days': 1})
        self.assertIn('You picked *2026-12-25* for the *Sunset Cruise*', same_day)

        summary = self._text('show_booking_summary', {
            'tour_name': 'Sunset Cruise', 'start_date': '2026-12-25', 'end_date': '2026-12-25', 'tour_duration_days': 1,
            'num_adults': 3, 'num_children': 0, 'price_per_adult': '55', 'total_cost': 165,
            'travelers_details': [{'name': 'Ann', 'age': '30'}], 'inquiry_email': 'ann@example.com'})
        self.assertIn('*Date:* 2026-12-25\n', summary)
        self.assertIn('*People:* 3 × $55.00 per person', summary)
        self.assertIn('$165.00', summary)


class SeasonalPricingTests(TestCase):
    """The final price is the seasonal price covering the cruise date, with its child price for under-12s."""

    def setUp(self):
        self.contact = Contact.objects.create(whatsapp_id='263770000074', name='Season Test')
        self.tour = Tour.objects.create(name='Season Cruise', base_price=Decimal('40.00'), is_active=True)
        self.cruise_day = timezone.localdate() + timedelta(days=30)
        SeasonalTourPrice.objects.create(tour=self.tour, start_date=self.cruise_day - timedelta(days=2),
                                         end_date=self.cruise_day + timedelta(days=2),
                                         price_per_adult=Decimal('60.00'), price_per_child=Decimal('25.00'))

    def _price(self, ages, day=None, valid='yes'):
        context = {'travelers_valid': valid,
                   'travelers_details': [{'name': f'T{i}', 'age': a} for i, a in enumerate(ages)]}
        context.update(price_booking_by_age(self.contact, context, {
            'tour_id': self.tour.pk, 'start_date': (day or self.cruise_day).isoformat()}))
        return context

    def test_season_of_the_cruise_date_with_child_price(self):
        ctx = self._price(['35', '33', '7'])
        self.assertEqual((ctx['num_adults'], ctx['num_children']), (2, 1))
        self.assertEqual(Decimal(ctx['total_cost']), Decimal('145.00'))  # 2 × 60 + 1 × 25
        self.assertTrue(ctx['price_is_seasonal'])

    def test_outside_the_season_uses_base_price(self):
        ctx = self._price(['35', '7'], day=self.cruise_day + timedelta(days=10))
        self.assertEqual(Decimal(ctx['total_cost']), Decimal('80.00'))
        self.assertFalse(ctx['price_is_seasonal'])

    def test_season_without_child_price_charges_adult_price(self):
        SeasonalTourPrice.objects.update(price_per_child=None)
        self.assertEqual(Decimal(self._price(['35', '7'])['total_cost']), Decimal('120.00'))

    def test_not_priced_until_travelers_are_valid(self):
        ctx = self._price(['35'], valid='no')
        self.assertNotIn('total_cost', ctx)

    def test_runs_in_the_booking_gate_and_summary_shows_it(self):
        gate = _step(BOOKING_FLOW, 'validate_travelers_before_booking')['config']['actions_to_run']
        self.assertEqual([a['action_type'] for a in gate], ['validate_travelers_details', 'price_booking_by_age'])

        ctx = {'tour_id': self.tour.pk, 'tour_name': 'Season Cruise', 'start_date': self.cruise_day.isoformat(),
               'end_date': self.cruise_day.isoformat(), 'tour_duration_days': 1, 'num_adults': 3, 'num_children': 0,
               'travelers_details': [{'name': 'Ann', 'age': '35', 'nationality': 'Zimbabwean', 'gender': 'Female',
                                      'id_number': 'ID1', 'type': 'adult'},
                                     {'name': 'Ben', 'age': '36', 'nationality': 'Zimbabwean', 'gender': 'Male',
                                      'id_number': 'ID2', 'type': 'adult'},
                                     {'name': 'Cara', 'age': '6', 'nationality': 'Zimbabwean', 'gender': 'Female',
                                      'id_number': '', 'type': 'child'}],
               'inquiry_email': 'ann@example.com'}
        _, ctx = _run(BOOKING_FLOW, 'validate_travelers_before_booking', self.contact, ctx)
        self.assertEqual(ctx['travelers_valid'], 'yes', ctx.get('travelers_validation_error'))
        actions, _ = _run(BOOKING_FLOW, 'show_booking_summary', self.contact, ctx)
        data = next(a for a in actions if a.get('type') == 'send_whatsapp_message')['data']
        summary = data['body']['text']
        self.assertIn('*Adults:* 2 × $60.00', summary)
        self.assertIn('*Children (under 12):* 1 × $25.00', summary)
        self.assertIn('_Seasonal price for', summary)
        self.assertIn('$145.00', summary)
