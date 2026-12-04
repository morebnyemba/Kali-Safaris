# whatsappcrm_backend/flows/actions.py

import logging
from decimal import Decimal
from django.utils import timezone
from django.utils.text import slugify

from customer_data.models import Booking, TourInquiry
from customer_data.traveler_validation import normalize_traveler, validate_traveler_list
from pdfs.services import generate_quote_pdf
from paynow_integration.services import PaynowService
from .utils import get_contact_from_context

logger = logging.getLogger(__name__)

class FlowActionRegistry:
    """
    A central registry for custom flow actions. This makes actions discoverable
    and prevents issues with circular imports or app loading order.
    """
    def __init__(self):
        self._actions = {}

    def register(self, name, func):
        self._actions[name] = func
        logger.info(f"Registered flow action: '{name}'")

    def get(self, name):
        return self._actions.get(name)

# Instantiate the registry
flow_action_registry = FlowActionRegistry()

def register_flow_action(name):
    """A decorator to register a flow action function."""
    def decorator(func):
        flow_action_registry.register(name, func)
        return func
    return decorator

@register_flow_action('create_booking_from_inquiry')
def create_booking_from_inquiry(contact, context: dict, params: dict) -> dict:
    """
    Creates a Booking from a completed TourInquiry. This is for custom tours
    where an agent will follow up with a quote.
    """
    contact = contact or get_contact_from_context(context)
    if not contact or not hasattr(contact, 'customer_profile') or not contact.customer_profile:
        logger.error("create_booking_from_inquiry: Could not find contact or customer profile in context.")
        return context

    inquiry_var = params.get('inquiry_context_var')
    inquiry_data = context.get(inquiry_var)
    if not inquiry_data or 'id' not in inquiry_data:
        logger.error(f"create_booking_from_inquiry: Inquiry object not found in context variable '{inquiry_var}'.")
        return context

    try:
        inquiry = TourInquiry.objects.get(id=inquiry_data['id'])
        timestamp = timezone.now().strftime('%Y%m%d%H%M')
        booking_ref = f"BK-INQ-{slugify(contact.name or 'user')[:5].upper()}-{timestamp}"

        booking = Booking.objects.create(
            customer=contact.customer_profile,
            booking_reference=booking_ref,
            tour_name=f"Custom Inquiry: {inquiry.destinations}",
            start_date=timezone.now().date(), # Placeholder, to be updated by agent
            end_date=timezone.now().date(),   # Placeholder
            number_of_adults=inquiry.number_of_travelers or 1,
            source=Booking.BookingSource.WHATSAPP,
            notes=f"Created from WhatsApp Inquiry ID: {inquiry.id}\n\n{inquiry.notes}",
            payment_status=Booking.PaymentStatus.PENDING,
        )
        
        inquiry.status = TourInquiry.InquiryStatus.CONVERTED
        inquiry.save(update_fields=['status'])

        save_to_var = params.get('save_booking_to', 'created_booking_from_inquiry')
        context[save_to_var] = {'booking_reference': booking.booking_reference}
        
        logger.info(f"Successfully created Booking {booking.booking_reference} from Inquiry {inquiry.id}.")
    except TourInquiry.DoesNotExist:
        logger.error(f"create_booking_from_inquiry: TourInquiry with ID {inquiry_data['id']} not found.")
    
    return context

@register_flow_action('initiate_tour_payment')
def initiate_tour_payment(contact, context: dict, params: dict) -> dict:
    """Initiates a Paynow payment for a tour booking."""
    from paynow_integration.constants import PAYNOW_IPN_CALLBACK_PATH
    
    contact = contact or get_contact_from_context(context)
    if not contact:
        logger.error("initiate_tour_payment: Could not find contact in context.")
        return context

    booking_var = params.get('booking_context_var')
    booking_data = context.get(booking_var)
    if not booking_data or 'id' not in booking_data:
        logger.error(f"initiate_tour_payment: Booking data not found in context variable '{booking_var}'.")
        return context

    amount_var = params.get('amount_to_pay_var')
    amount_to_pay = context.get(amount_var)
    if not isinstance(amount_to_pay, (int, float, str)):
        logger.error(f"initiate_tour_payment: Amount to pay not found or invalid in context variable '{amount_var}'.")
        return context

    try:
        booking = Booking.objects.get(pk=booking_data['id'])
        paynow_service = PaynowService(ipn_callback_url=PAYNOW_IPN_CALLBACK_PATH)
        payment_result = paynow_service.initiate_payment(
            booking=booking, 
            amount=Decimal(amount_to_pay),
            phone_number=context.get('payment_phone', ''),
            email=contact.customer_profile.email if hasattr(contact, 'customer_profile') else '',
            payment_method=context.get('payment_method', 'ecocash'),
            description=f"Tour booking payment for {booking.tour_name}"
        )
        context[params.get('save_to_variable', 'payment_result')] = payment_result
        logger.info(f"Successfully initiated Paynow payment for Booking {booking.booking_reference}.")
    except Booking.DoesNotExist:
        logger.error(f"initiate_tour_payment: Booking with ID {booking_data['id']} not found.")
    except Exception as e:
        logger.error(f"Error initiating Paynow payment: {e}", exc_info=True)
        context[params.get('save_to_variable', 'payment_result')] = {'error': str(e)}

    return context

@register_flow_action('initiate_paynow_payment')
def initiate_paynow_payment(contact, context: dict, params: dict) -> dict:
    """
    Initiates a Paynow payment with detailed parameters.
    Expected params:
        - booking_id: The booking ID from context
        - amount: The amount to pay
        - phone_number: Customer phone number  
        - email: Customer email
        - payment_method: One of 'ecocash', 'onemoney', 'innbucks'
        - save_to_variable: Variable name to save result (default: 'paynow_payment_result')
    """
    from paynow_integration.constants import PAYNOW_IPN_CALLBACK_PATH
    
    contact = contact or get_contact_from_context(context)
    if not contact:
        logger.error("initiate_paynow_payment: Could not find contact in context.")
        return context

    # Extract parameters from params_template
    booking_id = params.get('booking_id')
    amount = params.get('amount')
    phone_number = params.get('phone_number')
    email = params.get('email')
    payment_method = params.get('payment_method')
    
    # Validate required parameters
    if not all([booking_id, amount, phone_number, email, payment_method]):
        logger.error(f"initiate_paynow_payment: Missing required parameters. Got: {params}")
        context[params.get('save_to_variable', 'paynow_payment_result')] = {
            'success': False, 
            'message': 'Missing required payment parameters'
        }
        return context

    try:
        # Get the booking
        booking = Booking.objects.get(pk=booking_id)
        
        # Initialize Paynow service
        paynow_service = PaynowService(ipn_callback_url=PAYNOW_IPN_CALLBACK_PATH)
        
        # Initiate payment
        payment_result = paynow_service.initiate_payment(
            booking=booking,
            amount=Decimal(str(amount)),
            phone_number=phone_number,
            email=email,
            payment_method=payment_method,
            description=f"Tour booking payment for {booking.tour_name}"
        )
        
        # Save result to context
        context[params.get('save_to_variable', 'paynow_payment_result')] = payment_result
        
        if payment_result.get('success'):
            logger.info(f"Successfully initiated Paynow {payment_method} payment for Booking {booking.booking_reference}")
        else:
            logger.warning(f"Paynow payment initiation failed for Booking {booking.booking_reference}: {payment_result.get('message')}")
            
    except Booking.DoesNotExist:
        logger.error(f"initiate_paynow_payment: Booking with ID {booking_id} not found.")
        context[params.get('save_to_variable', 'paynow_payment_result')] = {
            'success': False,
            'message': 'Booking not found'
        }
    except Exception as e:
        logger.error(f"Error initiating Paynow payment: {e}", exc_info=True)
        context[params.get('save_to_variable', 'paynow_payment_result')] = {
            'success': False,
            'message': f'Error processing payment: {str(e)}'
        }

    return context

@register_flow_action('generate_and_save_quote_pdf')
def generate_and_save_quote_pdf_action(contact, context: dict, params: dict) -> dict:
    """Generates a PDF quote and saves its URL to the context."""
    save_to_var = params.get('save_to_variable', 'generated_pdf_url')
    pdf_url = generate_quote_pdf(context)
    if pdf_url:
        context[save_to_var] = pdf_url
    return context

@register_flow_action('create_placeholder_order')
def create_placeholder_order(contact, context: dict, params: dict) -> dict:
    """
    Creates a placeholder Booking record from a simple order number message.
    This is used by the `simple_add_order_flow`.
    """
    contact = contact or get_contact_from_context(context)
    if not contact or not hasattr(contact, 'customer_profile') or not contact.customer_profile:
        logger.error("create_placeholder_order: Could not find contact or customer profile in context.")
        return context

    order_number = params.get('order_number')
    if not order_number:
        logger.error("create_placeholder_order: 'order_number' not found in params.")
        return context

    try:
        Booking.objects.create(
            customer=contact.customer_profile,
            booking_reference=order_number,
            tour_name=f"Placeholder for Order: {order_number}",
            start_date=timezone.now().date(),
            end_date=timezone.now().date(),
            payment_status=Booking.PaymentStatus.PENDING,
            source=Booking.BookingSource.MANUAL_ENTRY,
            notes=f"Placeholder booking created by {contact.name or contact.whatsapp_id} via simple order flow."
        )
        logger.info(f"Successfully created placeholder booking {order_number} for contact {contact.id}.")
    except Exception as e:
        logger.error(f"Error creating placeholder booking {order_number}: {e}", exc_info=True)

    return context

def _extract_media_id(value) -> str:
    """
    Normalises an ID-document reference to a bare WhatsApp media id.

    A WhatsApp Flows PhotoPicker returns a list of objects
    (`[{"media_id": "...", "cdn_url": "...", "file_name": "..."}]`), which may
    reach us as a list, a dict, or the list's string repr after templating.
    The text-based path may hand us a plain media id string.
    """
    import ast
    import json

    if value is None:
        return ''
    if isinstance(value, str):
        text = value.strip()
        if not text or text.lower() in ('none', 'null', 'undefined'):
            return ''
        if text[0] in '[{':
            for parser in (json.loads, ast.literal_eval):
                try:
                    return _extract_media_id(parser(text))
                except (ValueError, SyntaxError, TypeError):
                    continue
            return ''
        return text
    if isinstance(value, (list, tuple)):
        for item in value:
            media_id = _extract_media_id(item)
            if media_id:
                return media_id
        return ''
    if isinstance(value, dict):
        return str(value.get('media_id') or value.get('id') or '').strip()
    return str(value).strip()


@register_flow_action('validate_travelers_details')
def validate_travelers_details(contact, context: dict, params: dict) -> dict:
    """
    Gate run before any Booking is created in the booking flow: requires
    complete details for every booked passenger.

    Sets `travelers_valid` ('yes'/'no') and `travelers_validation_error`.
    """
    travelers_var = params.get('travelers_context_var', 'travelers_details')
    try:
        expected = int(context.get('num_adults') or 0) + int(context.get('num_children') or 0)
    except (TypeError, ValueError):
        expected = 0

    _, error = validate_traveler_list(context.get(travelers_var), expected)
    context['travelers_valid'] = 'no' if error else 'yes'
    context['travelers_validation_error'] = error or ''
    if error:
        logger.warning(f"validate_travelers_details: blocking booking creation — {error}")
    return context


CHILD_UNDER_AGE = 12  # "children (under 12)", as the booking flow has always defined them


def _is_child(traveler) -> bool:
    if not isinstance(traveler, dict):
        return False
    age = str(traveler.get('age') or '').strip()
    if age.isdigit():
        return int(age) < CHILD_UNDER_AGE
    return str(traveler.get('type') or '').lower() == 'child'


@register_flow_action('price_booking_by_age')
def price_booking_by_age(contact, context: dict, params: dict) -> dict:
    """
    Final price once every traveller is known. Uses the seasonal price that
    covers the cruise date (resolve_tour_price, else the base price) and,
    when that season sets a child price, charges it for travellers under 12.
    Sets num_adults / num_children from the travellers' ages, price_per_adult,
    price_per_child, total_cost and price_is_seasonal. A cruise that prices
    smaller groups as its minimum (Tour.min_pax_rule 'charge') adds the
    missing heads at the adult price (charged_pax, min_pax_topup).

    Runs only after validate_travelers_details passed, so the traveller list
    is complete and the party size does not change.
    """
    from products_and_services.models import Tour, resolve_tour_price
    from .services import parse_date_filter

    travelers = context.get(params.get('travelers_context_var', 'travelers_details'))
    tour = Tour.objects.filter(pk=params.get('tour_id')).first()
    start = parse_date_filter(str(params.get('start_date') or '').strip())
    if context.get('travelers_valid') != 'yes' or not isinstance(travelers, list) or not travelers or not tour or not start:
        return {}

    adult_price, child_price = resolve_tour_price(tour, start)
    children = sum(1 for t in travelers if _is_child(t))
    adults = len(travelers) - children
    child_price = child_price if child_price is not None else adult_price
    # A cruise can price smaller groups as its minimum: the missing heads are charged at the adult price.
    topup = tour.charged_pax(len(travelers)) - len(travelers)
    total = (adult_price * (adults + topup) + child_price * children).quantize(Decimal('0.01'))
    seasonal = tour.seasonal_prices.filter(start_date__lte=start, end_date__gte=start, is_active=True,
                                           price_per_adult__isnull=False).exists()
    return {
        'num_adults': adults,
        'num_children': children,
        'price_per_adult': str(adult_price),
        'price_per_child': str(child_price),
        'total_cost': str(total),
        'price_is_seasonal': seasonal,
        'charged_pax': len(travelers) + topup,
        'min_pax_topup': topup,
    }


@register_flow_action('validate_current_traveler')
def validate_current_traveler(contact, context: dict, params: dict) -> dict:
    """
    Checks the passenger just entered (current_traveler_* variables) against
    the same rule as validate_travelers_details. Sets `current_traveler_valid`
    ('yes'/'no') and `current_traveler_validation_error`.
    """
    _, error = normalize_traveler({
        'name': context.get('current_traveler_name'),
        'age': context.get('current_traveler_age'),
        'nationality': context.get('current_traveler_nationality'),
        'gender': context.get('current_traveler_gender'),
        'id_number': context.get('current_traveler_id_number'),
        'medical': context.get('current_traveler_medical'),
    }, label=f"Traveler {context.get('traveler_index') or ''}".strip())
    context['current_traveler_valid'] = 'no' if error else 'yes'
    context['current_traveler_validation_error'] = error or ''
    return context


@register_flow_action('save_travelers_to_booking')
def save_travelers_to_booking(contact, context: dict, params: dict) -> dict:
    """
    Saves traveler details from the context to Traveler model instances
    associated with a booking.
    """
    from customer_data.models import Traveler
    
    booking_var = params.get('booking_context_var', 'created_booking')
    travelers_var = params.get('travelers_context_var', 'travelers_details')
    
    booking_data = context.get(booking_var)
    travelers_details = context.get(travelers_var, [])
    
    if not booking_data or 'id' not in booking_data:
        logger.error(f"save_travelers_to_booking: Booking data not found in context variable '{booking_var}'.")
        return context
    
    if not isinstance(travelers_details, list) or not travelers_details:
        logger.warning(f"save_travelers_to_booking: No traveler details found in context variable '{travelers_var}'.")
        return context
    
    contact = contact or get_contact_from_context(context)

    try:
        booking = Booking.objects.get(pk=booking_data['id'])

        # Never record more passengers than were booked (and paid for), and
        # make re-running this action (flow retry / resumed session) idempotent.
        booked_pax = (booking.number_of_adults or 0) + (booking.number_of_children or 0)
        existing_keys = {
            (n.strip().lower(), (i or '').strip().lower())
            for n, i in booking.travelers.values_list('name', 'id_number')
        }
        remaining_slots = max(booked_pax - len(existing_keys), 0) if booked_pax else None

        # Create Traveler instances for each traveler in the list
        travelers_created = 0
        for traveler_data in travelers_details:
            if not isinstance(traveler_data, dict):
                continue

            cleaned, error = normalize_traveler(traveler_data)
            if error:
                # validate_travelers_details gates booking creation, so this
                # only happens for data that bypassed the booking flow.
                logger.warning(f"Skipping traveler on booking {booking.booking_reference}: {error}")
                continue
            name = cleaned['name']
            id_document_media_id = _extract_media_id(traveler_data.get('id_document'))

            key = (name.lower(), cleaned['id_number'].lower())
            if key in existing_keys:
                logger.info(f"Traveler {name} already recorded on booking {booking.booking_reference}; skipping duplicate.")
                continue
            if remaining_slots is not None and remaining_slots <= 0:
                logger.warning(
                    f"Booking {booking.booking_reference} already has {booked_pax} traveler(s); "
                    f"not adding extra traveler {name}."
                )
                break

            traveler = Traveler.objects.create(booking=booking, **cleaned)
            existing_keys.add(key)
            if remaining_slots is not None:
                remaining_slots -= 1

            # Handle ID document if provided
            if id_document_media_id and contact:
                try:
                    from meta_integration.utils import download_whatsapp_media
                    from django.core.files.base import ContentFile
                    import mimetypes
                    
                    # Download the media from WhatsApp
                    download_result = download_whatsapp_media(
                        id_document_media_id,
                        contact.associated_app_config
                    )
                    
                    if download_result:
                        media_content, media_mime_type = download_result
                        
                        # Determine file extension from mime type
                        file_extension = mimetypes.guess_extension(media_mime_type) or '.jpg'
                        
                        # Save the document to the traveler
                        file_name = f"id_document_{traveler.id}{file_extension}"
                        traveler.id_document.save(file_name, ContentFile(media_content), save=True)
                        logger.info(f"Successfully saved ID document for traveler {name} (mime: {media_mime_type})")
                except Exception as e:
                    logger.error(f"Error saving ID document for traveler {name}: {e}", exc_info=True)
            
            travelers_created += 1
        
        logger.info(f"Successfully created {travelers_created} traveler records for Booking {booking.booking_reference}.")
        context['travelers_saved_count'] = travelers_created
        if booked_pax and booking.travelers.count() < booked_pax:
            logger.warning(
                f"Booking {booking.booking_reference}: only {booking.travelers.count()} of {booked_pax} "
                f"traveler(s) have details recorded; manifest will show the rest as pending."
            )
        
    except Booking.DoesNotExist:
        logger.error(f"save_travelers_to_booking: Booking with ID {booking_data['id']} not found.")
    except Exception as e:
        logger.error(f"Error saving travelers to booking: {e}", exc_info=True)
    
    return context


# --- Departure time slots (WhatsApp booking flow) -------------------------

# --- Choose a cruise (same list and prices as the website's "Choose Your Cruise" step) ---

# A WhatsApp list holds at most 10 rows. Two always go to "Custom tour" and
# "Main menu"; when the catalogue is longer than the rest, one more becomes
# "More cruises" and the cruises are shown a page at a time.
TOUR_LIST_MAX_ROWS = 10
TOUR_LIST_FIXED_ROWS = 2


def _tour_row_id(tour) -> str:
    return f"tour_{tour.pk}"


def _tour_price_text(price) -> str:
    price = Decimal(str(price or 0))
    return f"${price:,.0f}" if price == price.to_integral_value() else f"${price:,.2f}"


def _shorten(text: str, limit: int) -> str:
    text = ' '.join(str(text or '').split())
    if len(text) <= limit:
        return text
    cut = text[:limit - 1].rsplit(' ', 1)[0].rstrip(' ,(-·') or text[:limit - 1]
    return cut + '…'


def _tour_context(tour, today) -> dict:
    """What booking_flow needs to know about the chosen cruise."""
    from products_and_services.models import resolve_tour_price

    price, _ = resolve_tour_price(tour, today)
    return {
        'tour_id': tour.pk,
        'tour_name': tour.name.strip(),
        'tour_base_price': str(tour.base_price),
        'tour_duration_value': tour.duration_value,
        'tour_duration_unit': tour.duration_unit,
        'tour_duration_display': tour.get_duration_display_text(),
        'tour_price_from': _tour_price_text(price),
        'tour_description': _shorten(tour.description, 300),
        'tour_min_pax': tour.min_pax,
        'tour_min_pax_rule': tour.min_pax_rule,
    }


def _active_tours():
    from products_and_services.models import Tour

    return list(Tour.objects.filter(is_active=True).order_by('name'))


def _tour_row(tour, today) -> dict:
    from products_and_services.models import Tour

    tour_ctx = _tour_context(tour, today)
    title = _shorten(tour_ctx['tour_name'], 24)
    detail = [f"From {tour_ctx['tour_price_from']} pp", tour_ctx['tour_duration_display']]
    if tour.min_pax > 1:
        detail.append(f"priced for min {tour.min_pax}" if tour.min_pax_rule == Tour.MinPaxRule.CHARGE
                      else f"min {tour.min_pax} people")
    if title != tour_ctx['tour_name']:
        detail.insert(0, tour_ctx['tour_name'])  # the full name, since the title had to be cut
    elif tour.location:
        detail.append(tour.location.strip())
    return {'id': _tour_row_id(tour), 'title': title, 'description': _shorten(' · '.join(detail), 72)}


@register_flow_action('load_tour_options')
def load_tour_options(contact, context: dict, params: dict) -> dict:
    """
    Builds the WhatsApp list of bookable cruises with today's price and
    duration, like the website's cruise cards. Sets `tour_rows` (cruises),
    `tour_extra_rows` (more / custom tour / main menu), `tour_page`,
    `tour_pages` and `tours_available`.
    """
    tours = _active_tours()
    room = TOUR_LIST_MAX_ROWS - TOUR_LIST_FIXED_ROWS
    per_page = room if len(tours) <= room else room - 1
    pages = max((len(tours) + per_page - 1) // per_page, 1)
    try:
        page = int(params.get('page') or 0) % pages
    except (TypeError, ValueError):
        page = 0

    today = timezone.localdate()
    rows = [_tour_row(t, today) for t in tours[page * per_page:(page + 1) * per_page]]
    extra = []
    if pages > 1:
        last = page == pages - 1
        extra.append({'id': 'more_tours', 'title': '↩️ Back to first' if last else '➡️ More cruises',
                      'description': f'Page {page + 1} of {pages} · ' + ('see the first cruises again' if last else 'see the rest of our cruises')})
    extra += [
        {'id': 'custom_tour', 'title': '✨ Custom tour', 'description': 'Plan a private or tailor-made trip with our team'},
        {'id': 'back_to_menu', 'title': '◀️ Main menu', 'description': 'Back to all options'},
    ]
    return {'tour_rows': rows, 'tour_extra_rows': extra, 'tour_page': page, 'tour_pages': pages,
            'tours_available': bool(rows)}


@register_flow_action('select_tour_option')
def select_tour_option(contact, context: dict, params: dict) -> dict:
    """Matches the list reply to an active tour and sets the booking_flow context for it."""
    reply = str(params.get('reply_id') or '')
    tour = next((t for t in _active_tours() if _tour_row_id(t) == reply), None)
    if tour is None:
        return {'tour_valid': False}
    return {'tour_valid': True, **_tour_context(tour, timezone.localdate())}


def _slot_row_id(slot) -> str:
    return f"slot_{slot.start_time.strftime('%H%M')}"


def _departure_context(slot) -> dict:
    return {
        'start_time': slot.start_time.strftime('%H:%M'),
        'end_time': slot.end_time.strftime('%H:%M') if slot.end_time else '',
        'departure_display': slot.display,
    }


def _party_size(params: dict) -> int:
    try:
        return max(int(params.get('party') or 1), 1)
    except (TypeError, ValueError):
        return 1


def _tour_and_date(params: dict):
    from django.utils.dateparse import parse_date
    from products_and_services.models import Tour

    tour = Tour.objects.filter(pk=params.get('tour_id')).prefetch_related('time_slots').first()
    try:
        on_date = parse_date(str(params.get('start_date') or '')[:10])
    except ValueError:
        on_date = None
    return tour, on_date


@register_flow_action('load_departure_slots')
def load_departure_slots(contact, context: dict, params: dict) -> dict:
    """
    Works out the time-slot step for the chosen tour, date and party size.
    Sets `departure_state` to one of:
      'none'   - tour has no time slots: book by date only
      'chosen' - the tour has a single slot and it has room: picked for them
      'ask'    - show `departure_rows` (WhatsApp list rows) and let them choose
      'full'   - nothing bookable that day; `departure_full_reason` is
                 'departed' (all left already) or 'booked' (no seats for the party)
    Same rules as website checkout (products_and_services.departures).
    """
    from products_and_services.departures import has_room, open_slots, seats_left

    result = {'departure_state': 'none', 'departure_rows': [], 'departure_full_reason': '',
              'start_time': '', 'end_time': '', 'departure_display': ''}
    tour, on_date = _tour_and_date(params)
    if not tour or not on_date or not tour.active_time_slots():
        return result

    party = _party_size(params)
    not_departed = open_slots(tour, on_date)
    bookable = [s for s in not_departed if has_room(s, on_date, party)]
    if not bookable:
        result.update(departure_state='full', departure_full_reason='booked' if not_departed else 'departed')
    elif len(tour.active_time_slots()) == 1:
        result.update(departure_state='chosen', **_departure_context(bookable[0]))
    else:
        result['departure_state'] = 'ask'
        rows = []
        for s in bookable[:10]:  # WhatsApp lists: ≤10 rows, title ≤24 chars, description ≤72
            left = seats_left(s, on_date)
            detail = [s.label] if s.label else []
            if left is not None:
                detail.append(f"{left} seat{'s' if left != 1 else ''} left")
            rows.append({'id': _slot_row_id(s), 'title': s.time_range[:24], 'description': ' · '.join(detail)[:72]})
        result['departure_rows'] = rows
    return result


@register_flow_action('select_departure_slot')
def select_departure_slot(contact, context: dict, params: dict) -> dict:
    """Validates the list reply against slots that are still open and have room for the party."""
    from products_and_services.departures import has_room, open_slots

    tour, on_date = _tour_and_date(params)
    reply = str(params.get('reply_id') or '')
    slot = None
    if tour and on_date:
        slot = next((s for s in open_slots(tour, on_date) if _slot_row_id(s) == reply), None)
    if slot is None or not has_room(slot, on_date, _party_size(params)):
        return {'departure_valid': False}
    return {'departure_valid': True, **_departure_context(slot)}


@register_flow_action('check_departure_capacity')
def check_departure_capacity(contact, context: dict, params: dict) -> dict:
    """
    Re-checks the chosen departure just before payment: seats may have gone
    while the customer entered traveller details. Sets departure_still_open.
    Tours without slots always pass.
    """
    from products_and_services.departures import has_room, open_slots, parse_time

    tour, on_date = _tour_and_date(params)
    start = parse_time(params.get('start_time'))
    if not tour or not on_date or not start or not tour.active_time_slots():
        return {'departure_still_open': True}
    slot = next((s for s in open_slots(tour, on_date) if s.start_time == start), None)
    return {'departure_still_open': bool(slot and has_room(slot, on_date, _party_size(params)))}


# --- Pay balance / upload IDs (customer's own bookings only) ---

@register_flow_action('check_deposit_allowed')
def check_deposit_allowed(contact, context: dict, params: dict) -> dict:
    """deposit_allowed: the cruise is more than INSTALMENT_MIN_DAYS_AHEAD days away (same rule as the website)."""
    from customer_data.payment_plan import INSTALMENT_MIN_DAYS_AHEAD, instalments_allowed
    from .services import parse_date_filter  # same parsing the booking flow uses for start_date

    start = parse_date_filter(str(params.get('start_date') or '').strip())
    return {'deposit_allowed': bool(start and instalments_allowed(start)), 'deposit_min_days': INSTALMENT_MIN_DAYS_AHEAD}


def _open_bookings(contact):
    """This contact's bookings that still owe money or IDs, or are on hold waiting for a new date."""
    from django.db.models import Q
    from customer_data.manage_links import CLOSED_STATUSES, balance_due, is_on_hold, needs_id

    profile = getattr(contact, 'customer_profile', None) if contact else None
    if profile is None:
        return []
    today = timezone.localdate()
    bookings = (
        Booking.objects.filter(customer=profile)
        .filter(Q(end_date__gte=today) | Q(payment_status=Booking.PaymentStatus.ON_HOLD))
        .exclude(payment_status__in=CLOSED_STATUSES)
        .exclude(booking_reference__startswith='PENDING-')
        .prefetch_related('travelers')
        .order_by('start_date', 'start_time')
    )
    return [
        b for b in bookings
        if is_on_hold(b) or balance_due(b) > 0 or any(needs_id(t) for t in b.travelers.all())
    ]


@register_flow_action('load_open_bookings')
def load_open_bookings(contact, context: dict, params: dict) -> dict:
    """
    pb_state: 'none' | 'one' | 'many'. Rows are keyed by booking id, never by
    reference: paid bookings on one departure share a reference.
    """
    from customer_data.manage_links import balance_due

    bookings = _open_bookings(contact)[:10]  # WhatsApp list: ≤10 rows
    rows = []
    for b in bookings:
        due = balance_due(b)
        if b.payment_status == Booking.PaymentStatus.ON_HOLD:
            description = "On hold · choose a new date"
        else:
            detail = f"Balance ${due:.2f}" if due > 0 else "Paid · IDs needed"
            description = f"{b.start_date.strftime('%d %b %Y')} {b.departure_display} · {detail}"
        rows.append({'id': f"bk_{b.pk}", 'title': b.tour_name[:24], 'description': description.strip()[:72]})
    state = 'none' if not rows else ('one' if len(rows) == 1 else 'many')
    return {'pb_state': state, 'pb_rows': rows, 'pb_reply': rows[0]['id'] if len(rows) == 1 else ''}


@register_flow_action('select_open_booking')
def select_open_booking(contact, context: dict, params: dict) -> dict:
    """Validates the chosen row against the contact's own bookings and loads its payment/ID state."""
    from customer_data.manage_links import balance_due, can_pay, manage_url, needs_id
    from customer_data.payment_plan import minimum_charge

    reply = str(params.get('reply_id') or '')
    booking = next((b for b in _open_bookings(contact) if f"bk_{b.pk}" == reply), None)
    if booking is None:
        return {'pb_valid': False}
    due = balance_due(booking)
    missing = [t.name for t in booking.travelers.all() if needs_id(t)]
    payable = can_pay(booking)
    menu = []
    if payable:
        menu.append({'id': 'pb_full', 'title': 'Pay full balance', 'description': f"${due:.2f} now"})
        if due > minimum_charge(booking):
            menu.append({'id': 'pb_part', 'title': 'Pay an instalment', 'description': f"Any amount from ${minimum_charge(booking):.2f} to ${due:.2f}"})
    on_hold = booking.payment_status == Booking.PaymentStatus.ON_HOLD
    menu.append({
        'id': 'pb_link', 'title': 'Choose a new date' if on_hold else ('Upload IDs / pay online' if missing else 'Get secure link'),
        'description': (f"${booking.amount_paid:.2f} kept as credit" if on_hold
                        else ('IDs needed: ' + ', '.join(missing))[:72] if missing else 'Card, Omari or EcoCash on our website'),
    })
    return {
        'pb_valid': True,
        'pb_booking_id': str(booking.pk),
        'pb_reference': booking.booking_reference,
        'pb_tour': booking.tour_name,
        'pb_date': 'on hold — choose a new date' if on_hold else f"{booking.start_date.strftime('%d %b %Y')} {booking.departure_display}".strip(),
        'pb_total': f"{booking.total_amount:.2f}",
        'pb_paid': f"{booking.amount_paid:.2f}",
        'pb_balance': f"{due:.2f}",
        'pb_minimum': f"{minimum_charge(booking):.2f}",
        'pb_missing_ids': ', '.join(missing),
        'pb_link': manage_url(booking),
        'pb_menu_rows': menu,
    }


@register_flow_action('check_instalment_amount')
def check_instalment_amount(contact, context: dict, params: dict) -> dict:
    """pb_amount_valid / pb_amount_error for an amount the customer typed (or the full balance)."""
    from decimal import InvalidOperation
    from customer_data.manage_links import ManageLinkError, validate_instalment

    booking = next((b for b in _open_bookings(contact) if str(b.pk) == str(params.get('booking_id'))), None)
    if booking is None:
        return {'pb_amount_valid': False, 'pb_amount_error': "That booking can't take payments any more."}
    raw = str(params.get('amount') or '').replace('$', '').replace(',', '').strip()
    try:
        amount = Decimal(raw).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError):
        return {'pb_amount_valid': False, 'pb_amount_error': "Please send just the amount, e.g. 50 or 50.00."}
    try:
        validate_instalment(booking, amount)
    except ManageLinkError as exc:
        return {'pb_amount_valid': False, 'pb_amount_error': str(exc)}
    return {'pb_amount_valid': True, 'pb_amount_error': '', 'pb_amount': f"{amount:.2f}"}
