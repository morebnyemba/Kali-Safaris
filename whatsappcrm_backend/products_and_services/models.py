from django.db import models
from django.utils.translation import gettext_lazy as _
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.urls import reverse

class Tour(models.Model):
    """
    Represents a tour package offered by the agency.
    This replaces the previous Product model.
    """
    # Constants for validation and conversion
    MINUTES_PER_HOUR = 60
    HOURS_PER_DAY = 24
    MINUTES_PER_DAY = HOURS_PER_DAY * MINUTES_PER_HOUR  # 1440
    HOURS_PER_YEAR = 365 * HOURS_PER_DAY  # 8760 hours
    DAYS_PER_YEAR = 365
    
    class TourCategory(models.TextChoices):
        SAFARI = 'safari', _('Safari')
        CULTURAL = 'cultural', _('Cultural Tour')
        ADVENTURE = 'adventure', _('Adventure & Sports')
        CITY = 'city', _('City Tour')
        CUSTOM = 'custom', _('Custom Package')
    
    class MinPaxRule(models.TextChoices):
        REFUSE = 'refuse', _('Refuse smaller groups')
        CHARGE = 'charge', _('Smaller groups pay for the minimum')

    class DurationUnit(models.TextChoices):
        HOURS = 'hours', _('Hours')
        DAYS = 'days', _('Days')
        MINUTES = 'minutes', _('Minutes')

    name = models.CharField(_("Tour Name"), max_length=255)
    description = models.TextField(_("Description"), blank=True)
    category = models.CharField(
        _("Category"),
        max_length=20,
        choices=TourCategory.choices,
        default=TourCategory.SAFARI
    )
    base_price = models.DecimalField(_("Base Price"), max_digits=10, decimal_places=2, help_text=_("Base price per adult."))
    
    # New flexible duration field
    duration_value = models.PositiveIntegerField(
        _("Duration Value"),
        default=1,
        help_text=_("Numeric value for the duration (e.g., 2, 30, 1)")
    )
    duration_unit = models.CharField(
        _("Duration Unit"),
        max_length=10,
        choices=DurationUnit.choices,
        default=DurationUnit.DAYS,
        help_text=_("Unit of time for the duration")
    )
    
    # Keep old field for backward compatibility
    duration_days = models.PositiveIntegerField(
        _("Duration in Days"),
        default=1,
        help_text=_("Deprecated: Use duration_value and duration_unit instead. This field is kept for backward compatibility.")
    )
    
    location = models.CharField(_("Location / Region"), max_length=255, blank=True)
    image = models.ImageField(_("Tour Image"), upload_to='tours/', blank=True, null=True, help_text=_("A representative image for the tour."))
    min_pax = models.PositiveIntegerField(
        _("Minimum people"),
        default=1,
        validators=[MinValueValidator(1)],
        help_text=_("Minimum pax / heads for this cruise. 1 = no minimum."),
    )
    min_pax_rule = models.CharField(
        _("Below the minimum"),
        max_length=10,
        choices=MinPaxRule.choices,
        default=MinPaxRule.REFUSE,
        help_text=_("What happens when a smaller group books: refuse the booking, or let them book and charge "
                    "for the minimum number of people (e.g. 2 people pay for 4)."),
    )
    is_active = models.BooleanField(_("Is Active"), default=True, help_text=_("Is this tour currently available for booking?"))

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name
    
    def refuses_party(self, people: int) -> bool:
        """True when this group is below the minimum and the cruise refuses smaller groups."""
        return self.min_pax_rule == self.MinPaxRule.REFUSE and people < self.min_pax

    def charged_pax(self, people: int) -> int:
        """How many people the booking is priced for: the minimum, when smaller groups pay for it."""
        if self.min_pax_rule == self.MinPaxRule.CHARGE:
            return max(people, self.min_pax)
        return people

    def get_duration_display_text(self):
        """Returns a human-readable duration string."""
        value = self.duration_value
        
        if self.duration_unit == self.DurationUnit.MINUTES:
            if value == 1:
                return "1 minute"
            return f"{value} minutes"
        elif self.duration_unit == self.DurationUnit.HOURS:
            if value == 1:
                return "1 hour"
            return f"{value} hours"
        else:  # DAYS
            if value == 1:
                return "1 day"
            return f"{value} days"
    
    def get_duration_in_days(self):
        """Returns duration converted to days (for backward compatibility)."""
        if self.duration_unit == self.DurationUnit.MINUTES:
            # Convert minutes to days (rounded up using ceiling division)
            return max(1, (self.duration_value + self.MINUTES_PER_DAY - 1) // self.MINUTES_PER_DAY)
        elif self.duration_unit == self.DurationUnit.HOURS:
            # Convert hours to days (rounded up using ceiling division)
            return max(1, (self.duration_value + self.HOURS_PER_DAY - 1) // self.HOURS_PER_DAY)
        return self.duration_value
    
    def active_time_slots(self):
        """Bookable departure slots, earliest first. Empty for tours without fixed departures."""
        return [slot for slot in self.time_slots.all() if slot.is_active]

    def clean(self):
        """Validate duration values."""
        if self.duration_value <= 0:
            raise ValidationError({'duration_value': 'Duration value must be greater than 0.'})
        
        if self.duration_unit == self.DurationUnit.MINUTES and self.duration_value > self.HOURS_PER_YEAR * self.MINUTES_PER_HOUR:
            raise ValidationError({
                'duration_value': f'Duration in minutes cannot exceed {self.HOURS_PER_YEAR * self.MINUTES_PER_HOUR} (1 year).'
            })
        
        if self.duration_unit == self.DurationUnit.HOURS and self.duration_value > self.HOURS_PER_YEAR:
            raise ValidationError({
                'duration_value': f'Duration in hours cannot exceed {self.HOURS_PER_YEAR} (1 year).'
            })
        
        if self.duration_unit == self.DurationUnit.DAYS and self.duration_value > self.DAYS_PER_YEAR:
            raise ValidationError({
                'duration_value': f'Duration in days cannot exceed {self.DAYS_PER_YEAR} (1 year).'
            })
    
    def save(self, *args, **kwargs):
        """Auto-sync duration_days with new duration fields for backward compatibility."""
        self.full_clean()
        # Update duration_days based on new fields
        self.duration_days = self.get_duration_in_days()
        super().save(*args, **kwargs)

    class Meta:
        ordering = ['name']
        verbose_name = _("Tour Package")
        verbose_name_plural = _("Tour Packages")


class TourTimeSlot(models.Model):
    """
    A departure customers can book, e.g. 08:00–10:00 "Sunrise". Tours with no
    slots (day trips, venue hire) are booked by date only. Bookings copy the
    slot's times rather than linking to it, so editing a slot later never
    rewrites past bookings.
    """
    tour = models.ForeignKey(Tour, on_delete=models.CASCADE, related_name='time_slots', verbose_name=_("Tour"))
    start_time = models.TimeField(_("Starts"))
    end_time = models.TimeField(_("Ends"), null=True, blank=True,
                                help_text=_("Optional. Leave blank for open-ended trips such as \"until after sunset\"."))
    label = models.CharField(_("Label"), max_length=40, blank=True,
                             help_text=_("Optional name shown to customers, e.g. \"Sunrise\" or \"Breakfast\"."))
    is_active = models.BooleanField(_("Bookable"), default=True)
    capacity = models.PositiveIntegerField(
        _("Seats"), null=True, blank=True,
        help_text=_("Passengers this departure can take per day. Leave blank for no limit."),
    )

    class Meta:
        ordering = ['start_time']
        verbose_name = _("Time Slot")
        verbose_name_plural = _("Time Slots")
        constraints = [
            models.UniqueConstraint(fields=['tour', 'start_time'], name='unique_tour_slot_start'),
        ]

    def clean(self):
        if self.end_time and self.start_time and self.end_time <= self.start_time:
            raise ValidationError({'end_time': _("The end time must be after the start time.")})

    @property
    def time_range(self) -> str:
        start = self.start_time.strftime('%H:%M')
        return f"{start}–{self.end_time.strftime('%H:%M')}" if self.end_time else start

    @property
    def display(self) -> str:
        return f"{self.label} · {self.time_range}" if self.label else self.time_range

    def __str__(self):
        return f"{self.tour.name} {self.display}"


class SeasonalTourPrice(models.Model):
    """
    Represents seasonal pricing for tours.
    Allows different prices for different date ranges.
    """
    tour = models.ForeignKey(
        Tour,
        on_delete=models.CASCADE,
        related_name='seasonal_prices',
        verbose_name=_("Tour")
    )
    start_date = models.DateField(_("Start Date"), help_text=_("Start date of the pricing period"))
    end_date = models.DateField(_("End Date"), help_text=_("End date of the pricing period"))
    price_per_adult = models.DecimalField(
        _("Price Per Adult"),
        max_digits=10,
        decimal_places=2,
        help_text=_("Price per adult for this period")
    )
    price_per_child = models.DecimalField(
        _("Price Per Child"),
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True,
        help_text=_("Price per child for this period (optional, defaults to adult price)")
    )
    is_active = models.BooleanField(_("Is Active"), default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.tour.name} - {self.start_date} to {self.end_date}"

    class Meta:
        ordering = ['tour', 'start_date']
        verbose_name = _("Seasonal Tour Price")
        verbose_name_plural = _("Seasonal Tour Prices")


def seasonal_price_for(tour: Tour, on_date):
    """The active SeasonalTourPrice (with an adult price) covering `on_date`, latest-starting first, or None."""
    return (
        tour.seasonal_prices.filter(
            start_date__lte=on_date,
            end_date__gte=on_date,
            is_active=True,
            price_per_adult__isnull=False,
        )
        .order_by('-start_date')
        .first()
    )


def resolve_tour_price(tour: Tour, on_date):
    """
    Single source of truth for what a tour costs on a given date: the active
    SeasonalTourPrice covering `on_date` if one exists, else the tour's
    base_price. Used both by the public tour listing (so the website shows
    the live price) and by payment endpoints (so what gets charged is
    computed here, not trusted from the client).

    Returns (price_per_adult, price_per_child_or_none).
    """
    seasonal = seasonal_price_for(tour, on_date)
    if seasonal is not None:
        return seasonal.price_per_adult, seasonal.price_per_child
    return tour.base_price, None


class GalleryImage(models.Model):
    """
    A photo on the public website's gallery page. Staff add, edit and delete
    these in the admin; the website reads them from /crm-api/gallery/.
    """
    class Category(models.TextChoices):
        BOAT = 'boat', _('Boats & Cruises')
        SUNSET = 'sunset', _('Sunset')
        SUNRISE = 'sunrise', _('Sunrise')
        LUNCH = 'lunch', _('Lunch')
        JETTY = 'jetty', _('Jetty Venue')

    image = models.ImageField(_("Image"), upload_to='gallery/')
    category = models.CharField(_("Category"), max_length=20, choices=Category.choices, default=Category.BOAT)
    caption = models.CharField(_("Caption"), max_length=200, blank=True, help_text=_("Optional. Shown on the photo and used as its description for screen readers."))
    year = models.PositiveSmallIntegerField(_("Year"), blank=True, null=True, help_text=_("Optional. The year the photo was taken."))
    sort_order = models.PositiveIntegerField(_("Sort Order"), default=0, help_text=_("Lower numbers appear first."))
    is_active = models.BooleanField(_("Show on website"), default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.caption or f"{self.get_category_display()} photo #{self.pk}"

    def file_path(self) -> str:
        """
        Site-relative URL that streams the photo through this backend. The website
        proxies /crm-api/ to us, so photos load without separate media hosting. The
        version segment changes whenever the entry is saved, so the URL can be
        cached for a long time and still pick up a replaced photo. No trailing
        slash: the website redirects those away, and its proxy adds it back.
        """
        return reverse('gallery_api:gallery_image_file', args=[self.pk, int(self.updated_at.timestamp())]).rstrip('/')

    def clean(self):
        if self.year is not None and not 1900 <= self.year <= 2100:
            raise ValidationError({'year': _("Enter a four-digit year.")})

    class Meta:
        ordering = ['sort_order', '-created_at']
        verbose_name = _("Gallery Image")
        verbose_name_plural = _("Gallery Images")
