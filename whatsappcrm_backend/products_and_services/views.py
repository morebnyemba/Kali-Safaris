"""
Public, read-only views for tour packages.

The WhatsApp bot reads live tour data straight from the Tour and
SeasonalTourPrice models (see
flows/definitions/view_available_tours_flow.py). This module exposes the
same source of truth over HTTP so the marketing website's trip listing and
booking form always match what customers see on WhatsApp, instead of a
hardcoded list that can drift out of sync.
"""
import mimetypes
from datetime import date

from django.http import FileResponse, Http404, HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods
from rest_framework import permissions, viewsets
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser

from .departures import availability, serialize_slot
from .models import GalleryImage, Tour, resolve_tour_price
from .serializers import GalleryImageSerializer


def _serialize_tour(tour: Tour, today: date, request: HttpRequest) -> dict:
    price_per_adult, price_per_child = resolve_tour_price(tour, today)
    image_url = request.build_absolute_uri(tour.image.url) if tour.image else None

    return {
        'id': tour.id,
        'name': tour.name,
        'description': tour.description,
        'category': tour.category,
        'category_display': tour.get_category_display(),
        'location': tour.location,
        'base_price': str(tour.base_price),
        'price_per_adult': str(price_per_adult),
        'price_per_child': str(price_per_child) if price_per_child is not None else None,
        'duration_value': tour.duration_value,
        'duration_unit': tour.duration_unit,
        'duration_days': tour.duration_days,
        'duration_display': tour.get_duration_display_text(),
        'min_pax': tour.min_pax,
        'min_pax_rule': tour.min_pax_rule,
        'image_url': image_url,
        'time_slots': [serialize_slot(slot) for slot in tour.active_time_slots()],
    }


@require_http_methods(["GET"])
def public_tours_list_view(request: HttpRequest) -> JsonResponse:
    """
    GET /crm-api/tours/

    Public list of active tour packages, with the same seasonal pricing
    resolution the WhatsApp "View Available Tours" flow uses. No
    authentication required — this is marketing/booking data, not customer
    data.
    """
    today = date.today()
    tours = Tour.objects.filter(is_active=True).prefetch_related('time_slots').order_by('name')
    data = [_serialize_tour(tour, today, request) for tour in tours]

    return JsonResponse({'success': True, 'count': len(data), 'tours': data})


@require_http_methods(["GET"])
def public_gallery_list_view(request: HttpRequest) -> JsonResponse:
    """
    GET /crm-api/gallery/

    Public list of the photos shown on the website gallery, in display order.
    """
    images = GalleryImage.objects.filter(is_active=True).exclude(image='')
    data = [
        {
            'id': image.id,
            'url': image.file_path(),
            'category': image.category,
            'category_display': image.get_category_display(),
            'caption': image.caption,
            'year': image.year,
        }
        for image in images
    ]
    return JsonResponse({'success': True, 'count': len(data), 'images': data})


@require_http_methods(["GET", "HEAD"])
def public_gallery_image_view(request: HttpRequest, pk: int, version: int) -> FileResponse:
    """GET /crm-api/gallery/<pk>/<version>/ — the photo file itself."""
    # Hidden photos are unpublished, not private: they still load here so the
    # admin and the CRM dashboard (which can't send its login with an <img>)
    # can preview them. Only the list above decides what the website shows.
    image = get_object_or_404(GalleryImage, pk=pk)
    if not image.image:
        raise Http404
    try:
        file = image.image.open('rb')
    except FileNotFoundError:
        raise Http404
    response = FileResponse(file, content_type=mimetypes.guess_type(image.image.name)[0] or 'application/octet-stream')
    response['Cache-Control'] = 'public, max-age=31536000, immutable'
    return response


class GalleryImageViewSet(viewsets.ModelViewSet):
    """
    /crm-api/gallery/manage/ — the CRM dashboard's gallery manager: list,
    upload, edit (caption, year, category, order, visibility, replace photo)
    and delete. Deleting also removes the file (see signals.py).
    """
    serializer_class = GalleryImageSerializer
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    pagination_class = None  # A gallery is a few dozen photos; the page shows them all.

    def get_queryset(self):
        queryset = GalleryImage.objects.all()
        category = self.request.query_params.get('category')
        if category in GalleryImage.Category.values:
            queryset = queryset.filter(category=category)
        return queryset


@require_http_methods(["GET"])
def tour_availability_view(request: HttpRequest, tour_id: int) -> JsonResponse:
    """
    GET /crm-api/tours/<id>/availability/?date=YYYY-MM-DD

    Time slots for one date with seats left (null = no limit) and whether each
    has already departed. Public: it exposes headcounts, never who booked.
    """
    from django.utils.dateparse import parse_date

    tour = Tour.objects.filter(pk=tour_id, is_active=True).prefetch_related('time_slots').first()
    if tour is None:
        return JsonResponse({'success': False, 'message': 'Tour not found.'}, status=404)
    try:
        on_date = parse_date(request.GET.get('date') or '')
    except ValueError:  # well-formed but impossible, e.g. 2026-02-30
        on_date = None
    if on_date is None:
        return JsonResponse({'success': False, 'message': 'Pass ?date=YYYY-MM-DD.'}, status=400)
    return JsonResponse({'success': True, 'date': on_date.isoformat(), 'slots': availability(tour, on_date)})


@require_http_methods(["GET"])
def tour_price_view(request: HttpRequest, tour_id: int) -> JsonResponse:
    """
    GET /crm-api/tours/<id>/price/?date=YYYY-MM-DD

    Per-person prices for one cruise date, as checkout will charge them
    (products_and_services.pricing): the seasonal price covering that date,
    its child price for under-12s, and the cruise's minimum rule.
    """
    from django.utils.dateparse import parse_date
    from .pricing import CHILD_UNDER_AGE, prices_on

    tour = Tour.objects.filter(pk=tour_id, is_active=True).first()
    if tour is None:
        return JsonResponse({'success': False, 'message': 'Tour not found.'}, status=404)
    try:
        on_date = parse_date(request.GET.get('date') or '')
    except ValueError:
        on_date = None
    if on_date is None:
        return JsonResponse({'success': False, 'message': 'Pass ?date=YYYY-MM-DD.'}, status=400)
    prices = prices_on(tour, on_date)
    return JsonResponse({
        'success': True,
        'date': on_date.isoformat(),
        'price_per_adult': str(prices.adult),
        'price_per_child': str(prices.child),
        'seasonal': prices.seasonal,
        'child_under_age': CHILD_UNDER_AGE,
        'min_pax': tour.min_pax,
        'min_pax_rule': tour.min_pax_rule,
    })
