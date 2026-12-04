"""
Minimum group size per cruise (Tour.min_pax): shown on the tour listing and
the WhatsApp cruise list, and enforced by website checkout and the WhatsApp
booking flow.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase

from cbz_integration.views import PricingError, _resolve_or_create_booking
from conversations.models import Contact
from customer_data.models import Booking
from flows.actions import load_tour_options, price_booking_by_age, select_tour_option
from flows.definitions.booking_flow import BOOKING_FLOW
from flows.models import Flow, FlowStep, FlowTransition
from flows.services import _evaluate_transition_condition, _execute_step_actions
from products_and_services.models import Tour


def _traveler(name):
    return {'name': name, 'age': 30, 'nationality': 'Zimbabwean', 'gender': 'Female',
            'id_number': f'ID-{name}', 'type': 'adult'}


def _step(name):
    return next(s for s in BOOKING_FLOW['steps'] if s['name'] == name)


class MinPaxTests(TestCase):
    def setUp(self):
        Tour.objects.all().delete()
        self.tour = Tour.objects.create(name='Group Cruise', base_price=Decimal('20.00'), min_pax=4, is_active=True)
        self.open_tour = Tour.objects.create(name='Any Size Cruise', base_price=Decimal('20.00'), is_active=True)
        self.contact = Contact.objects.create(whatsapp_id='263770000073', name='Min Test')
        self.day = date.today() + timedelta(days=5)

    def _checkout(self, people, tour_name='Group Cruise'):
        payload = {'booking_details': {
            'tour_name': tour_name, 'selected_date': self.day.isoformat(), 'number_of_people': people,
            'customer': {'full_name': 'Ann Moyo', 'email': 'ann@example.com', 'phone': '0771234567'},
            'travelers': [_traveler(f'T{i}') for i in range(people)],
        }}
        return _resolve_or_create_booking(payload, Decimal('20.00') * people)

    def test_default_is_no_minimum(self):
        self.assertEqual(self.open_tour.min_pax, 1)
        booking, _ = self._checkout(1, 'Any Size Cruise')
        self.assertEqual(booking.number_of_adults, 1)

    def test_website_checkout_refuses_a_smaller_group(self):
        with self.assertRaises(PricingError) as ctx:
            self._checkout(3)
        self.assertIn('at least 4 people', str(ctx.exception))
        self.assertEqual(Booking.objects.count(), 0)
        booking, _ = self._checkout(4)
        self.assertEqual(booking.number_of_adults, 4)

    def test_tour_listing_exposes_min_pax(self):
        tours = {t['name']: t for t in self.client.get('/crm-api/tours/', HTTP_HOST='localhost').json()['tours']}
        self.assertEqual(tours['Group Cruise']['min_pax'], 4)
        self.assertEqual(tours['Any Size Cruise']['min_pax'], 1)

    def test_whatsapp_list_shows_minimum(self):
        rows = {r['title']: r['description'] for r in load_tour_options(self.contact, {}, {})['tour_rows']}
        self.assertIn('min 4 people', rows['Group Cruise'])
        self.assertNotIn('min', rows['Any Size Cruise'])
        self.assertEqual(select_tour_option(self.contact, {}, {'reply_id': f'tour_{self.tour.pk}'})['tour_min_pax'], 4)

    def _below_minimum(self, context):
        transition_def = _step('set_party_size')['transitions'][0]
        self.assertEqual(transition_def['to_step'], 'ask_party_below_minimum')
        step = FlowStep(name='set_party_size', step_type='action', flow=Flow(name='booking_flow'))
        transition = FlowTransition(current_step=step, condition_config=transition_def['condition_config'])
        return _evaluate_transition_condition(transition, self.contact, {}, context, None)

    def test_whatsapp_flow_reads_min_pax_and_asks_again_below_it(self):
        step_def = _step('query_tour_details')
        self.assertIn('min_pax', step_def['config']['actions_to_run'][0]['fields_to_return'])
        step = FlowStep(name='set_tour_duration', step_type='action', config=_step('set_tour_duration')['config'])
        _, ctx = _execute_step_actions(step, self.contact, {'tour_details': [{'duration_days': 1, 'min_pax': 4}]})
        self.assertEqual(int(ctx['tour_min_pax']), 4)

        self.assertTrue(self._below_minimum({'num_people': '3', 'tour_min_pax': '4'}))
        self.assertFalse(self._below_minimum({'num_people': '4', 'tour_min_pax': '4'}))
        self.assertFalse(self._below_minimum({'num_people': '1'}))  # no minimum known: never blocks
        self.assertEqual(_step('ask_party_below_minimum')['transitions'][0]['to_step'], 'set_party_size')

    def test_whatsapp_question_mentions_minimum(self):
        step = FlowStep(name='ask_number_of_travelers', step_type='question',
                        config=_step('ask_number_of_travelers')['config'])
        actions, _ = _execute_step_actions(step, self.contact, {'tour_name': 'Group Cruise', 'tour_min_pax': 4})
        text = next(a for a in actions if a.get('type') == 'send_whatsapp_message')['data']['body']
        self.assertIn('groups of *4 or more*', text)
        self.assertIn('e.g. *4*', text)


class MinPaxChargeTests(TestCase):
    """Cruises set to 'charge': smaller groups can book but pay for the minimum."""

    def setUp(self):
        Tour.objects.all().delete()
        self.tour = Tour.objects.create(name='Charter Cruise', base_price=Decimal('20.00'), min_pax=4,
                                        min_pax_rule=Tour.MinPaxRule.CHARGE, is_active=True)
        self.contact = Contact.objects.create(whatsapp_id='263770000072', name='Charge Test')
        self.day = date.today() + timedelta(days=5)

    def _checkout(self, people, amount):
        payload = {'booking_details': {
            'tour_name': 'Charter Cruise', 'selected_date': self.day.isoformat(), 'number_of_people': people,
            'customer': {'full_name': 'Ann Moyo', 'email': 'ann@example.com', 'phone': '0771234567'},
            'travelers': [_traveler(f'T{i}') for i in range(people)],
        }}
        return _resolve_or_create_booking(payload, Decimal(amount))

    def test_model_helpers(self):
        self.assertFalse(self.tour.refuses_party(2))
        self.assertEqual([self.tour.charged_pax(n) for n in (1, 4, 6)], [4, 4, 6])
        refuse = Tour(min_pax=4)
        self.assertTrue(refuse.refuses_party(2))
        self.assertEqual(refuse.charged_pax(2), 2)

    def test_website_charges_the_minimum(self):
        with self.assertRaises(PricingError) as ctx:
            self._checkout(2, '40.00')  # per-head price is not enough
        self.assertIn('$80.00', str(ctx.exception))
        booking, _ = self._checkout(2, '80.00')
        self.assertEqual((booking.number_of_adults, booking.total_amount), (2, Decimal('80.00')))
        booking, _ = self._checkout(5, '100.00')  # above the minimum: per head as usual
        self.assertEqual(booking.total_amount, Decimal('100.00'))

    def test_tour_listing_exposes_rule(self):
        tour = self.client.get('/crm-api/tours/', HTTP_HOST='localhost').json()['tours'][0]
        self.assertEqual((tour['min_pax'], tour['min_pax_rule']), (4, 'charge'))

    def test_whatsapp_list_and_question(self):
        row = load_tour_options(self.contact, {}, {})['tour_rows'][0]
        self.assertIn('priced for min 4', row['description'])
        step = FlowStep(name='ask_number_of_travelers', step_type='question',
                        config=_step('ask_number_of_travelers')['config'])
        actions, _ = _execute_step_actions(step, self.contact, {'tour_name': 'Charter Cruise', 'tour_min_pax': 4,
                                                                'tour_min_pax_rule': 'charge'})
        text = next(a for a in actions if a.get('type') == 'send_whatsapp_message')['data']['body']
        self.assertIn('Groups smaller than *4* pay for 4 people', text)

    def test_whatsapp_lets_small_group_book_and_charges_minimum(self):
        transition_def = _step('set_party_size')['transitions'][0]
        step = FlowStep(name='set_party_size', step_type='action', flow=Flow(name='booking_flow'))
        transition = FlowTransition(current_step=step, condition_config=transition_def['condition_config'])
        self.assertFalse(_evaluate_transition_condition(
            transition, self.contact, {}, {'num_people': '2', 'tour_min_pax': '4', 'tour_min_pax_rule': 'charge'}, None))

        ctx = {'travelers_valid': 'yes', 'travelers_details': [{'name': 'A', 'age': '30'}, {'name': 'B', 'age': '31'}]}
        ctx.update(price_booking_by_age(self.contact, ctx, {'tour_id': self.tour.pk, 'start_date': self.day.isoformat()}))
        self.assertEqual(Decimal(ctx['total_cost']), Decimal('80.00'))
        self.assertEqual((ctx['charged_pax'], ctx['min_pax_topup'], ctx['num_adults']), (4, 2, 2))

        ctx.update({'tour_name': 'Charter Cruise', 'start_date': self.day.isoformat(), 'tour_duration_days': 1,
                    'inquiry_email': 'ann@example.com'})
        step = FlowStep(name='show_booking_summary', step_type='question', config=_step('show_booking_summary')['config'])
        actions, _ = _execute_step_actions(step, self.contact, ctx)
        summary = next(a for a in actions if a.get('type') == 'send_whatsapp_message')['data']['body']['text']
        self.assertIn('*People:* 2 × $20.00 per person', summary)
        self.assertIn('*Minimum charge:* this cruise is priced for at least 4 people (+2 × $20.00)', summary)
        self.assertIn('$80.00', summary)
