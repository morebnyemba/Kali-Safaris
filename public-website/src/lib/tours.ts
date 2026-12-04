export interface TimeSlot {
  id: number;
  /** "HH:MM", Victoria Falls time — also what checkout sends as selected_time. */
  start: string;
  end: string | null;
  label: string;
  /** e.g. "Sunrise · 06:00–08:00" */
  display: string;
  /** Seats per day on this departure; null = no limit. */
  capacity: number | null;
}

export interface Tour {
  id: number;
  name: string;
  description: string;
  category: string;
  category_display: string;
  location: string;
  base_price: string;
  price_per_adult: string;
  price_per_child: string | null;
  duration_value: number;
  duration_unit: string;
  duration_days: number;
  duration_display: string;
  /** Smallest group that can book this cruise (minimum pax); 1 = no minimum. */
  min_pax?: number;
  /** Below the minimum: 'refuse' the booking, or 'charge' smaller groups for min_pax people. */
  min_pax_rule?: 'refuse' | 'charge';
  image_url: string | null;
  /** Admin-defined departures to choose from; empty when the trip has no fixed time. */
  time_slots: TimeSlot[];
}

interface ToursResponse {
  success: boolean;
  count: number;
  tours: Tour[];
}

const API_BASE = process.env.NEXT_PUBLIC_BACKEND_API_BASE ?? '';

/**
 * Fetches the same live tour catalogue (Tour + seasonal pricing) that the
 * WhatsApp "View Available Tours" flow reads, so the website never shows a
 * trip that doesn't exist in the backend.
 */
export async function fetchTours(): Promise<Tour[]> {
  const response = await fetch(`${API_BASE}/crm-api/tours/`, {
    cache: 'no-store',
  });

  if (!response.ok) {
    throw new Error(`Failed to load tours (status ${response.status})`);
  }

  const result = (await response.json()) as ToursResponse;
  if (!result.success) {
    throw new Error('Failed to load tours');
  }

  return result.tours;
}

let cached: Promise<Tour[]> | null = null;

/** One request per page view, shared by every section that lists tours. A failure is not cached. */
export function fetchToursOnce(): Promise<Tour[]> {
  cached ??= fetchTours().catch((err) => {
    cached = null;
    throw err;
  });
  return cached;
}

export function tourPriceUsd(tour: Tour): number {
  const price = Number(tour.price_per_adult ?? tour.base_price);
  return Number.isFinite(price) ? price : 0;
}
