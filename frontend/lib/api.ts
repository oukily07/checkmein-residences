import { createClient } from "@/lib/supabase";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

async function authHeader(): Promise<Record<string, string>> {
  const supabase = createClient();
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

class ApiError extends Error {
  status: number;
  constructor(status: number, body: string) {
    super(`API ${status}: ${body}`);
    this.status = status;
    this.name = "ApiError";
  }
}

async function request<T>(path: string, options: RequestInit = {}, authed = false, timeoutMs = 10000): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json", ...(options.headers as Record<string, string>) };
  if (authed) Object.assign(headers, await authHeader());

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${API_URL}${path}`, { ...options, headers, signal: controller.signal });
    if (!res.ok) {
      const body = await res.text();
      throw new ApiError(res.status, body);
    }
    // 204 No Content — nothing to parse
    if (res.status === 204) {
      return undefined as T;
    }
    return res.json() as Promise<T>;
  } finally {
    clearTimeout(timer);
  }
}

// ========== Types pour le contexte résidence meublée ==========

export interface ResidencePublic {
  name: string;
  logo_url: string | null;
  welcome_message: string | null;
  reception_phone: string | null;
  emergency_contact: string | null;
}

export interface ResidenceSettings {
  id: string;
  name: string;
  logo_url: string | null;
  welcome_message: string | null;
  reception_phone: string | null;
  whatsapp_number: string | null;
  emergency_contact: string | null;
}

export type ResidenceSettingsUpdate = Partial<Omit<ResidenceSettings, "id">>;

export interface CurrentUser {
  id: string;
  email: string;
  role: "super_admin" | "admin" | "staff";
  residence_id: string | null;
}

// --- Appartement (anciennement Room) ---
export interface Apartment {
  id: string;
  room_number: string;
  floor: string | null;
  is_active: boolean;

  // Infos fixes par appartement
  address: string | null;
  google_maps_url: string | null;
  parking_info: string | null;
  wifi_name: string | null;
  wifi_password: string | null;
  house_rules: string | null;
  arrival_instructions: string | null;
  residence_guide: string | null;
  checkin_time: string | null;
  checkout_time: string | null;
  building_name: string | null;
  requires_identity_scan: boolean;
  requires_signature: boolean;
  access_code_reveal_mode: string;
}

export interface ApartmentCreate {
  room_number: string;
  floor?: string;
  address?: string;
  google_maps_url?: string;
  parking_info?: string;
  wifi_name?: string;
  wifi_password?: string;
  house_rules?: string;
  arrival_instructions?: string;
  residence_guide?: string;
  checkin_time?: string;
  checkout_time?: string;
  building_name?: string;
  requires_identity_scan?: boolean;
  requires_signature?: boolean;
  access_code_reveal_mode?: string;
}

export interface ApartmentUpdate extends Partial<ApartmentCreate> {
  is_active?: boolean;
}

// --- Réservation (anciennement CheckIn) ---
export type BookingStatus =
  | "pending"
  | "link_sent"
  | "link_failed"
  | "link_opened"
  | "identity_verified"
  | "signed"
  | "completed"
  | "expired"
  | "cancelled";

export interface Booking {
  id: string;
  room_id: string;
  guest_id: string;
  created_by_staff_id: string | null;
  status: BookingStatus;
  number_of_guests: number;
  access_code: string;
  guest_name: string | null;
  guest_phone: string;
  guest_email: string | null;
  sent_at: string | null;
  delivery_status: string | null;
  booking_url?: string;
  arrival_time: string | null;
  created_at: string;
}

export interface BookingListItem {
  id: string;
  room_number: string;
  guest_first_name: string | null;
  guest_last_name: string | null;
  guest_phone: string;
  status: BookingStatus;
  identity_verified: boolean;
  signed: boolean;
  access_code: string;
  sent_at: string | null;
  delivery_status: string | null;
  booking_url?: string;
  created_at: string;
}

export interface BookingCreatePayload {
  room_id: string;
  access_code: string;
  guest_name: string;
  guest_phone: string;
  guest_email: string;
  number_of_guests?: number;
}

// --- Types existants conservés (nécessaires pour OCR/signature) ---
export interface CheckIn {
  id: string;
  room_id: string;
  guest_id: string;
  status: "pending" | "identity_verified" | "signed" | "completed";
  number_of_guests: number;
  arrival_time: string | null;
}

export interface Guest {
  id: string;
  first_name: string | null;
  last_name: string | null;
  email: string | null;
  phone: string | null;
  date_of_birth: string | null;
  nationality: string | null;
  gender: string | null;
}

export interface RoomOccupant {
  room: any;
  occupant: Guest | null;
  checkin_status: string | null;
  checkin_id: string | null;
  identity_verified: boolean;
  identity_mismatch: boolean;
  signed: boolean;
  arrival_time: string | null;
}

export interface IdentityConfirmResult extends CheckIn {
  has_mismatch: boolean;
  mismatch_fields: Record<string, boolean>;
}

export interface SuperResidence {
  id: string;
  name: string;
  is_active: boolean;
  logo_url: string | null;
  admin_count: number;
  room_count: number;
  checkin_count_24h: number;
  created_at: string;
}

export interface ResidenceListResponse {
  residences: SuperResidence[];
  total: number;
}

export interface ToggleServiceResult {
  residence_id: string;
  residence_name: string;
  is_active: boolean;
}

export interface CreateResidenceResult {
  residence_id: string;
  residence_name: string;
  admin_user_id: string;
  admin_email: string;
}

export interface ResetPasswordResult {
  user_id: string;
  email: string;
  email_sent: boolean;
}

export interface ReceptionCheckIn {
  id: string;
  room_number: string;
  status: "pending" | "identity_verified" | "signed" | "completed" | "expired";
  guest: Guest;
  identity_verified: boolean;
  identity_mismatch: boolean;
  signed: boolean;
  arrival_time: string | null;
}

export interface OcrResult {
  first_name: string | null;
  last_name: string | null;
  date_of_birth: string | null;
  nationality: string | null;
  gender: string | null;
  document_number: string | null;
  expiration_date: string | null;
  raw_text: string;
  glare_detected: boolean;
  mrz_source: boolean;
  mrz_found: boolean;
  mrz_valid: boolean | null;
  mrz_checksum_errors: string[];
  confidence: "high" | "medium" | "low";
}

export interface BookingPublicOut {
  booking_id: string;
  status: string;
  number_of_guests: number;
  guest_phone: string;
  guest_email: string | null;
  access_code: string;

  // Apartment info
  room_number: string;
  floor: string | null;
  building_name: string | null;
  address: string | null;
  google_maps_url: string | null;
  parking_info: string | null;
  wifi_name: string | null;
  wifi_password: string | null;
  house_rules: string | null;
  arrival_instructions: string | null;
  residence_guide: string | null;
  checkin_time: string | null;
  checkout_time: string | null;
  requires_identity_scan: boolean;
  requires_signature: boolean;
  access_code_reveal_mode: string;

  // Residence info
  residence_name: string;
  residence_logo_url: string | null;
  welcome_message: string | null;
  reception_phone: string | null;
  emergency_contact: string | null;
}

export interface VerifyFieldResult {
  field: string;
  match: boolean | null;
  distance: number | null;
  suggestion: string | null;
}

export const api = {
  // ---- Public guest flow (no auth) ----
  resolveRoomCode: (code: string) => request<ResidencePublic>(`/r/${code}`),

  resolveBookingLink: (code: string) => request<BookingPublicOut>(`/r/${code}/booking`),

  startCheckin: (code: string, payload: { email?: string; phone: string; number_of_guests: number }) =>
    request<CheckIn>(`/checkins/public/${code}/start`, { method: "POST", body: JSON.stringify(payload) }),

  uploadIdentity: async (checkinId: string, documentType: "passport" | "national_id", file: File, quality?: { laplacianVariance?: number; sharpness?: string; brightness?: string }) => {
    const form = new FormData();
    form.append("document_type", documentType);
    form.append("file", file);
    if (quality?.laplacianVariance != null) {
      form.append("capture_laplacian_variance", String(quality.laplacianVariance));
      form.append("capture_sharpness", quality.sharpness ?? "ok");
      form.append("capture_brightness", quality.brightness ?? "ok");
    }
    const res = await fetch(`${API_URL}/checkins/public/${checkinId}/identity`, { method: "POST", body: form });
    if (!res.ok) {
      const body = await res.text();
      throw new ApiError(res.status, body);
    }
    return res.json();
  },

  confirmIdentity: (
    checkinId: string,
    payload: { first_name: string; last_name: string; date_of_birth?: string; nationality?: string; gender?: string; document_number?: string; expiration_date?: string }
  ) => request<IdentityConfirmResult>(`/checkins/public/${checkinId}/identity/confirm`, { method: "POST", body: JSON.stringify(payload) }),

  verifyField: (checkinId: string, payload: { field: string; user_input?: string; ocr_value?: string }) =>
    request<VerifyFieldResult>(`/checkins/public/${checkinId}/identity/verify-field`, { method: "POST", body: JSON.stringify(payload) }),

  sign: (checkinId: string, payload: { image_base64: string; accepted_terms: boolean; accepted_privacy_policy: boolean }) =>
    request<CheckIn>(`/checkins/public/${checkinId}/sign`, { method: "POST", body: JSON.stringify(payload) }),

  // ========== NOUVEAU FLUX : Réservations (host dashboard) ==========

  createBooking: (payload: BookingCreatePayload) =>
    request<Booking>(`/reservations`, { method: "POST", body: JSON.stringify(payload) }, true),

  listBookings: () => request<BookingListItem[]>(`/reservations`, {}, true),

  updateBooking: (bookingId: string, payload: Partial<BookingCreatePayload>) =>
    request<Booking>(`/reservations/${bookingId}`, { method: "PATCH", body: JSON.stringify(payload) }, true),

  resendBookingLink: (bookingId: string) =>
    request<Booking>(`/reservations/${bookingId}/resend`, { method: "POST" }, true),

  cancelBooking: (bookingId: string) =>
    request<Booking>(`/reservations/${bookingId}/cancel`, { method: "POST" }, true),

  // ========== Appartements (anciennement Rooms) ==========

  listApartments: (building?: string) =>
    request<Apartment[]>(`/rooms${building ? `?building=${encodeURIComponent(building)}` : ""}`, {}, true),

  getApartment: (roomId: string) => request<Apartment>(`/rooms/${roomId}`, {}, true),

  createApartment: (payload: ApartmentCreate) =>
    request<Apartment>(`/rooms`, { method: "POST", body: JSON.stringify(payload) }, true),

  updateApartment: (roomId: string, payload: ApartmentUpdate) =>
    request<Apartment>(`/rooms/${roomId}`, { method: "PATCH", body: JSON.stringify(payload) }, true),

  deleteRoom: (roomId: string) => request<void>(`/rooms/${roomId}`, { method: "DELETE" }, true),

  searchRooms: (q: string) => request<RoomOccupant[]>(`/rooms/search?q=${encodeURIComponent(q)}`, {}, true),

  // ========== Compte (anciennement Hotel settings) ==========

  getMyAccount: () => request<ResidenceSettings>(`/residences/me`, {}, true),

  updateMyAccount: (payload: ResidenceSettingsUpdate) =>
    request<ResidenceSettings>(`/residences/me`, { method: "PATCH", body: JSON.stringify(payload) }, true),

  uploadAccountLogo: async (file: File) => {
    const headers = await authHeader();
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(`${API_URL}/residences/me/logo`, { method: "POST", body: form, headers: { ...headers } });
    if (!res.ok) throw new Error(`Upload failed: ${res.status}`);
    return res.json() as Promise<ResidenceSettings>;
  },

  // ---- Authenticated dashboard (legacy, kept for backward compat) ----
  me: () => request<CurrentUser>(`/auth/me`, {}, true),

  listCheckins: () => request<ReceptionCheckIn[]>(`/checkins`, {}, true),

  listRooms: () => request<any[]>(`/rooms`, {}, true),

  createRoom: (payload: { room_number: string; floor?: string }) =>
    request<any>(`/rooms`, { method: "POST", body: JSON.stringify(payload) }, true),

  regenerateQr: (roomId: string) => request<any>(`/rooms/${roomId}/regenerate-qr`, { method: "POST" }, true),

  listGuests: (search?: string) => request<Guest[]>(`/guests${search ? `?search=${encodeURIComponent(search)}` : ""}`, {}, true),

  getMyResidence: () => request<ResidenceSettings>(`/residences/me`, {}, true),

  updateMyResidence: (payload: ResidenceSettingsUpdate) =>
    request<ResidenceSettings>(`/residences/me`, { method: "PATCH", body: JSON.stringify(payload) }, true),

  uploadResidenceLogo: async (file: File) => {
    const headers = await authHeader();
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(`${API_URL}/residences/me/logo`, { method: "POST", body: form, headers: { ...headers } });
    if (!res.ok) throw new Error(`Upload failed: ${res.status}`);
    return res.json() as Promise<ResidenceSettings>;
  },

  inviteStaff: (payload: { email: string; full_name: string; role?: string }) =>
    request(`/auth/staff/invite`, { method: "POST", body: JSON.stringify(payload) }, true),

  listStaff: () => request<unknown[]>(`/auth/staff`, {}, true),

  getCheckinsWsUrl: async (residenceId: string): Promise<string> => {
    const supabase = createClient();
    const { data } = await supabase.auth.getSession();
    const token = data.session?.access_token ?? "";
    const wsBase = API_URL.replace(/^http/, "ws");
    return `${wsBase}/checkins/ws/${residenceId}?token=${encodeURIComponent(token)}`;
  },

  // ---- Super admin — hotel management (requires super_admin role) ----
  listResidences: () => request<ResidenceListResponse>(`/super/residences`, {}, true),

  createResidenceWithAdmin: (payload: { residence_name: string; admin_email: string; admin_full_name: string }) =>
    request<CreateResidenceResult>(`/super/residences`, { method: "POST", body: JSON.stringify(payload) }, true),

  toggleResidenceService: (residenceId: string, isActive: boolean) =>
    request<ToggleServiceResult>(`/super/residences/${residenceId}/toggle-service`, { method: "PATCH", body: JSON.stringify({ is_active: isActive }) }, true),

  resetAdminPassword: (residenceId: string) =>
    request<ResetPasswordResult[]>(`/super/residences/${residenceId}/reset-password`, { method: "POST" }, true),
};
