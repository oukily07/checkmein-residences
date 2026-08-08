import { createClient } from "@/lib/supabase";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

async function authHeader(): Promise<Record<string, string>> {
  const supabase = createClient();
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export class ApiError extends Error {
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

export interface ResidenceSettings {
  id: string;
  name: string;
  logo_url: string | null;
  welcome_message: string | null;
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

// Réponse d'une invitation admin/staff — email_sent dit la VÉRITÉ sur
// l'envoi de l'email brandé (faux si config Resend invalide ou compte déjà
// actif). Le dashboard doit l'afficher, pas prétendre que l'invitation est partie.
export interface InviteResult {
  id: string;
  email: string;
  role: "super_admin" | "admin" | "staff";
  residence_id: string | null;
  email_sent: boolean;
  note: string | null;
}

// --- Appartement (anciennement Room) ---
export interface Apartment {
  id: string;
  room_number: string;
  floor: string | null;
  is_active: boolean;
  is_occupied: boolean;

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
  useful_contacts: string | null;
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
  useful_contacts?: string;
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
  stay_duration: number | null;
  checkin_date: string | null;
  checkout_date: string | null;
  access_code: string;
  guest_name: string | null;
  guest_phone: string;
  guest_email: string | null;
  sent_at: string | null;
  delivery_status: string | null;
  booking_url: string | null;
  arrival_time: string | null;
  created_at: string;
}

export interface BookingListItem {
  id: string;
  room_number: string;
  building_name: string | null;
  guest_first_name: string | null;
  guest_last_name: string | null;
  guest_phone: string;
  status: BookingStatus;
  stay_duration: number | null;
  checkin_date: string | null;
  checkout_date: string | null;
  identity_verified: boolean;
  signed: boolean;
  access_code: string;
  sent_at: string | null;
  delivery_status: string | null;
  booking_url: string | null;
  created_at: string;
}

export interface BookingDetail {
  id: string;
  room_id: string;
  guest_id: string;
  created_by_staff_id: string | null;
  status: BookingStatus;
  number_of_guests: number;
  stay_duration: number | null;
  checkin_date: string | null;
  checkout_date: string | null;
  access_code: string;
  guest_phone: string;
  guest_email: string | null;
  sent_at: string | null;
  delivery_status: string | null;
  booking_url: string | null;
  arrival_time: string | null;
  created_at: string;
  updated_at: string | null;

  // Guest info
  guest_first_name: string | null;
  guest_last_name: string | null;

  // Apartment info
  room_number: string;
  building_name: string | null;
  floor: string | null;
  address: string | null;
  wifi_name: string | null;
  wifi_password: string | null;
  checkin_time: string | null;
  checkout_time: string | null;
  parking_info: string | null;

  // Status
  identity_verified: boolean;
  signed: boolean;
  identity_doc_type: string | null;
  identity_doc_number: string | null;
  identity_confirmed_at: string | null;
}

export interface BookingCreatePayload {
  room_id: string;
  access_code: string;
  guest_name: string;
  guest_phone: string;
  // Optionnel : WhatsApp (Infobip) est le canal principal, l'email (Resend)
  // n'est qu'un repli. Le backend accepte son absence.
  guest_email?: string;
  number_of_guests?: number;
  stay_duration?: number;
  checkin_date?: string;
  checkout_date?: string;
}

// PATCH d'une réservation : les dates peuvent être explicitement effacées
// (null), d'où un type dédié distinct de BookingCreatePayload. Omit d'abord
// les dates du Partial, sinon l'intersection les rétrécit à string.
export type BookingUpdatePayload = Omit<Partial<BookingCreatePayload>, "checkin_date" | "checkout_date"> & {
  checkin_date?: string | null;
  checkout_date?: string | null;
};

// --- Types existants conservés (nécessaires pour OCR/signature) ---
export interface CheckIn {
  id: string;
  room_id: string;
  guest_id: string;
  status: "pending" | "link_sent" | "link_failed" | "link_opened" | "identity_verified" | "signed" | "completed" | "expired" | "cancelled";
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
  email_sent: boolean;
  email_note: string | null;
}

export interface ResetPasswordResult {
  user_id: string;
  email: string;
  email_sent: boolean;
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
  // Champs MRZ auto-corrigés par la réparation à un caractère près (serveur) :
  // le check digit était erroné et UNE seule substitution l'a rétabli.
  // Informatif — la valeur corrigée est déjà dans les champs ci-dessus.
  mrz_repaired?: string[];
  confidence: "high" | "medium" | "low";
  // État de l'OCR côté serveur (envoyé par le backend depuis la version
  // « erreurs OCR explicites »). ``ocr_ok=false`` ⇒ le moteur d'analyse a
  // échoué (modèle absent / téléchargement / inférence) : ``ocr_error_code``
  // et ``ocr_error`` expliquent POURQUOI, pour un message client clair au
  // lieu du retour vide silencieux d'avant. Absents sur les anciens résultats.
  ocr_ok?: boolean;
  ocr_error_code?: string | null;
  ocr_error?: string | null;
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
  // lang est la locale i18n choisie par le client (fr/en/es/de/ar) — le
  // backend la mémorise pour envoyer les emails de confirmation/rappel
  // dans sa langue.
  resolveBookingLink: (code: string, lang?: string) =>
    request<BookingPublicOut>(`/r/${code}/booking${lang ? `?lang=${encodeURIComponent(lang)}` : ""}`),

  uploadIdentity: async (
    checkinId: string,
    documentType: "passport" | "national_id",
    file: File,
    quality?: { laplacianVariance?: number; sharpness?: string; brightness?: string },
    side?: string,
    token?: string,
    // Callback de progression (non bloquant) : stage 1 = 5 s, 2 = 15 s,
    // 3 = 60 s. La page l'utilise pour afficher « toujours en cours » —
    // ce callback NE coupe JAMAIS la requête.
    onProgress?: (stage: number) => void,
  ) => {
    const form = new FormData();
    form.append("document_type", documentType);
    form.append("file", file);
    form.append("side", side ?? "front");
    if (quality?.laplacianVariance != null) {
      form.append("capture_laplacian_variance", String(quality.laplacianVariance));
      form.append("capture_sharpness", quality.sharpness ?? "ok");
      form.append("capture_brightness", quality.brightness ?? "ok");
    }
    const qs = token ? `?token=${encodeURIComponent(token)}` : "";

    // UN SEUL timeout dur (120 s) coupe la requête. Le premier scan charge le
    // modèle OCR (téléchargement des poids + inférence, 10-60 s sur Railway) :
    // on ne tue donc JAMAIS la requête avant cette limite, sinon le guest voit
    // « analyse » puis un échec à chaque premier scan. À 120 s on coupe et on
    // lève 408 (message client dédié : réessayer ou saisir manuellement).
    const controller = new AbortController();
    const hardLimit = setTimeout(() => controller.abort(), 120_000);

    // Étapes INFORMATIVES (5/15/60 s) : via onProgress, la page affiche un
    // statut au lieu de laisser le guest croire que l'analyse est gelée.
    const progressStages = [
      { at: 5_000, stage: 1 },
      { at: 15_000, stage: 2 },
      { at: 60_000, stage: 3 },
    ];
    const progressTimers = progressStages.map(({ at, stage }) =>
      setTimeout(() => {
        if (!controller.signal.aborted) onProgress?.(stage);
      }, at),
    );

    try {
      const res = await fetch(`${API_URL}/checkins/public/${checkinId}/identity${qs}`, {
        method: "POST",
        body: form,
        signal: controller.signal,
      });
      if (!res.ok) {
        const body = await res.text();
        throw new ApiError(res.status, body);
      }
      return res.json() as Promise<OcrResult>;
    } catch (e) {
      if (controller.signal.aborted) {
        // Le timeout dur (120 s) a coupé la requête → serveur trop lent ou
        // indisponible. On distingue ce cas d'une erreur réseau classique
        // pour afficher le bon message client (réessayer / saisir manuellement).
        throw new ApiError(408, "OCR request timed out");
      }
      throw e;
    } finally {
      clearTimeout(hardLimit);
      progressTimers.forEach(clearTimeout);
    }
  },

  confirmIdentity: (
    checkinId: string,
    payload: {
      first_name: string;
      last_name: string;
      date_of_birth?: string;
      nationality?: string;
      gender?: string;
      document_number?: string;
      expiration_date?: string;
      // « Continuer quand même » après un refus du portail de nom (409) :
      // procède à la vérification MAIS marque le document mismatch pour l'hôte.
      override_name_gate?: boolean;
    },
    token?: string
  ) => request<IdentityConfirmResult>(`/checkins/public/${checkinId}/identity/confirm${token ? `?token=${encodeURIComponent(token)}` : ""}`, { method: "POST", body: JSON.stringify(payload) }),

  verifyField: (checkinId: string, payload: { field: string; user_input?: string; ocr_value?: string }) =>
    request<VerifyFieldResult>(`/checkins/public/${checkinId}/identity/verify-field`, { method: "POST", body: JSON.stringify(payload) }),

  sign: (checkinId: string, payload: { image_base64: string; accepted_terms: boolean; accepted_privacy_policy: boolean }, token?: string) =>
    request<CheckIn>(`/checkins/public/${checkinId}/sign${token ? `?token=${encodeURIComponent(token)}` : ""}`, { method: "POST", body: JSON.stringify(payload) }),

  // ========== NOUVEAU FLUX : Réservations (host dashboard) ==========

  createBooking: (payload: BookingCreatePayload) =>
    request<Booking>(`/reservations`, { method: "POST", body: JSON.stringify(payload) }, true),

  listBookings: (params?: { page?: number; per_page?: number; status?: string; building?: string; q?: string }) => {
    const search = new URLSearchParams();
    if (params?.page) search.set("page", String(params.page));
    if (params?.per_page) search.set("per_page", String(params.per_page));
    if (params?.status) search.set("status", params.status);
    if (params?.building) search.set("building", params.building);
    if (params?.q) search.set("q", params.q);
    const qs = search.toString();
    return request<{ items: BookingListItem[]; total: number; page: number; per_page: number; total_pages: number }>(
      `/reservations${qs ? `?${qs}` : ""}`,
      {},
      true,
    );
  },

  getBooking: (bookingId: string) =>
    request<BookingDetail>(`/reservations/${bookingId}`, {}, true),

  updateBooking: (bookingId: string, payload: BookingUpdatePayload) =>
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

  // URL signée (1h) des images de la pièce d'identité d'un occupant,
  // indexée par face : { front: {url, expires_in_seconds}, back?: {...} }
  getIdentityDocumentUrl: (checkinId: string) =>
    request<Record<string, { url: string; expires_in_seconds: number }>>(
      `/checkins/${checkinId}/identity/document-url`,
      {},
      true,
    ),

  // ========== Compte (paramètres résidence) ==========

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

  // ---- Auth / current user (used by dashboard layout for role gating) ----
  me: () => request<CurrentUser>(`/auth/me`, {}, true),

  // ---- Super admin — residence management (requires super_admin role) ----
  listResidences: () => request<ResidenceListResponse>(`/super/residences`, {}, true),

  createResidenceWithAdmin: (payload: { residence_name: string; admin_email: string; admin_full_name: string }) =>
    request<CreateResidenceResult>(`/super/residences`, { method: "POST", body: JSON.stringify(payload) }, true),

  toggleResidenceService: (residenceId: string, isActive: boolean) =>
    request<ToggleServiceResult>(`/super/residences/${residenceId}/toggle-service`, { method: "PATCH", body: JSON.stringify({ is_active: isActive }) }, true),

  resetAdminPassword: (residenceId: string) =>
    request<ResetPasswordResult[]>(`/super/residences/${residenceId}/reset-password`, { method: "POST" }, true),

  // Inviter un admin/staff sur une résidence EXISTANTE (super admin only) —
  // email brandé Resend (lien /accept-invite). La réponse expose email_sent :
  // si faux, l'email n'est PAS parti (config Resend / compte déjà actif).
  inviteStaff: (payload: { email: string; full_name: string; role: "admin" | "staff"; residence_id: string }) =>
    request<InviteResult>(`/auth/staff/invite`, { method: "POST", body: JSON.stringify(payload) }, true),
};
