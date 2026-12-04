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
from flows.actions import load_tour_options, select_tour_option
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
