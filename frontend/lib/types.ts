export type DataMode = "fixture" | "live";
export type BudgetScope = "flights" | "flights_and_lodging" | "full";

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
  include_hotels: boolean;
  hotel_preferences: HotelPreferences;
  max_flight_hours: number;
  continent: string | null;
  country: string | null;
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

export interface MonthlyClimate {
  month: number;
  daily_high_c: number | null;
  daily_low_c: number | null;
  wet_day_fraction: number | null;
  sample_count: number;
}

export interface CostSource {
  url: string;
  title: string | null;
  retrieved_at: string | null;
}

export interface LodgingSample {
  name: string;
  property_type: string | null;
  nightly: number | null;
  total: number | null;
  currency: string;
  rating: number | null;
  source_url: string | null;
  property_token?: string | null;
  google_hotels_url?: string | null;
  is_cheapest: boolean;
  is_typical: boolean;
}

export interface CostEstimate {
  currency: string;
  per_person: boolean;
  nights: number | null;
  rooms: number | null;
  occupancy: number | null;
  flight: number | null;
  lodging: number | null;
  lodging_min: number | null;
  lodging_max: number | null;
  lodging_nightly: number | null;
  lodging_nightly_min: number | null;
  lodging_nightly_max: number | null;
  lodging_source: "serpapi_google_hotels" | "research" | "fixture" | null;
  lodging_fetched_at: string | null;
  lodging_property: string | null;
  lodging_property_type: string | null;
  lodging_source_url: string | null;
  lodging_quotes_count: number | null;
  lodging_samples?: LodgingSample[];
  daily_spending_min: number | null;
  daily_spending_max: number | null;
  daily_spending_basis: string | null;
  daily_spending_detail: string | null;
  daily_spending_fetched_at: string | null;
  daily_spending_sources: CostSource[];
  research_confidence: "low" | "medium" | "high" | null;
  total_min: number | null;
  total_max: number | null;
  completeness: "complete" | "partial" | "unknown";
  assumptions: string[];
}

export interface InterestFit {
  interest: string;
  score: number | null;
  rationale: string | null;
}

export interface ReportHighlight {
  kind: "activity" | "event" | "food";
  title: string;
  summary: string | null;
  event_date: string | null;
  source_url: string | null;
}

export interface DestinationReport {
  stable_id: string;
  travel_year: number;
  month: number;
  version: number;
  fetched_at: string;
  partial: boolean;
  daily_spending_min: number | null;
  daily_spending_max: number | null;
  daily_spending_basis: string | null;
  daily_spending_detail: string | null;
  lodging_nightly_min: number | null;
  lodging_nightly_max: number | null;
  confidence: "low" | "medium" | "high" | null;
  interest_fit: InterestFit[];
  highlights: ReportHighlight[];
  sources: CostSource[];
}

export interface Candidate {
  destination: Destination;
  flight: FlightOffer | null;
  alternative_flight: FlightOffer | null;
  climate: ClimateSummary | null;
  monthly_climate: MonthlyClimate[] | null;
  cost: CostEstimate | null;
  /** Present when the backend researched the destination: costs, interests, highlights. */
  report?: DestinationReport | null;
  /** Missing or partial research: ranked below complete candidates on a tie. */
  provisional?: boolean;
  interests_source?: "research" | "curated" | null;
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
  tavily_calls: number;
  llm_calls: number;
  llm_tokens: number;
  serpapi_monthly_used: number | null;
  budget_scope: BudgetScope;
  hotels_enabled: boolean;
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

export type SearchJobStatus = "queued" | "running" | "done" | "failed";

export interface SearchProgressEvent {
  type: "progress";
  stage: "discovery" | "climate" | "research" | "shortlist" | "rendering" | string;
  message: string;
  elapsed_s?: number;
  count?: number;
  done?: number;
  total?: number;
  destination?: string;
  cached?: boolean;
  failed?: boolean;
}

export interface SearchJobStart {
  id: string;
  status: SearchJobStatus;
}

export interface SearchJobState {
  id: string;
  status: SearchJobStatus;
  progress: SearchProgressEvent | null;
  error: string | null;
  result: SearchResponse | null;
}

export interface Health {
  status: "ok";
  mode: DataMode;
  version: string;
  hotels_enabled: boolean;
}

export interface UsageItem {
  provider: "serpapi" | "tavily" | "open_meteo";
  label: string;
  used: number;
  limit: number;
  unit: string;
  period: "month" | "day";
  approximate: boolean;
}

export interface UsageBalance {
  provider: "deepseek";
  currency: string;
  total: number;
  granted: number | null;
  topped_up: number | null;
  is_available: boolean;
  fetched_at: string;
  note: string;
}

export interface UsageResponse {
  generated_at: string;
  items: UsageItem[];
  balances: UsageBalance[];
}

export interface User {
  id: number;
  email: string;
  display_name: string;
  is_admin: boolean;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface AdminUser extends User {
  search_count: number;
}

export interface UserCreate {
  email: string;
  display_name: string;
  password: string;
  is_admin: boolean;
}

export interface UserUpdate {
  display_name?: string;
  password?: string;
  is_admin?: boolean;
  is_active?: boolean;
}

export interface ProfileUpdate {
  display_name?: string;
  current_password?: string;
  new_password?: string;
}

export interface HistorySummary {
  id: number;
  created_at: string;
  title: string;
  origin_airports: string[];
  earliest_departure: string;
  latest_return: string;
  duration_min: number;
  duration_max: number;
  travelers: number;
  budget_per_person_eur: number;
  budget_scope: BudgetScope;
  mode: DataMode;
  candidate_count: number;
  shortlisted_count: number;
}

export interface HistoryDetail extends HistorySummary {
  request: SearchRequest;
  response: SearchResponse;
}

export interface HistoryPage {
  items: HistorySummary[];
  total: number;
  limit: number;
  offset: number;
}
