export type DataMode = "fixture" | "live";
export type BudgetScope = "flights" | "flights_and_lodging";

export interface HotelPreferences {
  min_rating: 3.5 | 4.0 | 4.5 | null;
  free_cancellation: boolean;
  include_vacation_rentals: boolean;
}

export interface WeightConfig {
  budget: number;
  climate: number;
  interests: number;
  logistics: number;
  context: number;
}

export interface SearchRequest {
  origin_airports: string[];
  earliest_departure: string;
  latest_return: string;
  duration_min: number;
  duration_max: number;
  travelers: number;
  budget_per_person_eur: number;
  budget_scope: BudgetScope;
  hotel_preferences: HotelPreferences;
  max_flight_hours: number;
  interests: string[];
  climate_preferences: string[];
  nationality?: string | null;
  weight_config: WeightConfig;
  free_text?: string | null;
}

export interface SearchDefaults {
  origins: string;
  earliest_departure: string;
  latest_return: string;
  duration_min: number;
  duration_max: number;
  travelers: number;
  budget: number;
  budget_scope: BudgetScope;
  max_flight_hours: number;
  interests: string;
}

export interface Destination {
  stable_id: string;
  name: string;
  country: string;
  airport: string;
  lat: number;
  lon: number;
  timezone: string | null;
  interests: string[];
}

export interface FlightOffer {
  origin: string | null;
  destination: string;
  departure_date: string;
  return_date: string;
  duration_minutes: number;
  stops: number;
  price: number | null;
  currency: string;
  price_basis: "round_trip_per_person" | "one_way_per_person" | "unknown";
  party_size: number | null;
  provider: string | null;
  fetched_at: string;
  source_url: string | null;
  limitations: string[];
}

export interface ClimateSummary {
  kind: "historical" | "forecast";
  period: string;
  sample_count: number;
  daily_high_c: number | null;
  daily_low_c: number | null;
  wet_day_fraction: number | null;
  wind_max_kmh: number | null;
  source: string;
  limitations: string[];
}

export interface CostEstimate {
  currency: string;
  per_person: boolean;
  nights: number | null;
  rooms: number | null;
  occupancy: number | null;
  flight: number | null;
  lodging: number | null;
  lodging_nightly: number | null;
  lodging_fetched_at: string | null;
  daily_spending_min: number | null;
  daily_spending_max: number | null;
  total_min: number | null;
  total_max: number | null;
  completeness: "complete" | "partial" | "unknown";
  assumptions: string[];
}

export interface Candidate {
  destination: Destination;
  flight: FlightOffer | null;
  climate: ClimateSummary | null;
  cost: CostEstimate | null;
  shortlisted: boolean;
  budget_verdict: "within" | "over" | "unknown" | null;
  score: number | null;
  component_scores: Record<string, number> | null;
  score_coverage: number | null;
  warnings: string[];
}

export interface SearchMeta {
  provider_calls: number;
  provider_calls_by_provider: Record<string, number>;
  serpapi_monthly_used: number | null;
  budget_scope: BudgetScope;
  shortlist: string[];
  candidate_limit: number;
  discovery_mode: "explore" | "flights_curated" | "fixture" | null;
  filtered: Record<string, number>;
  no_results_reason: string | null;
  warnings: string[];
}

export interface SearchResponse {
  mode: DataMode;
  generated_at: string;
  candidates: Candidate[];
  meta: SearchMeta;
}
