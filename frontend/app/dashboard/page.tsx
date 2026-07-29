"use client";

import { useEffect, useState, useCallback } from "react";
import { api, Apartment, ApartmentUpdate, Booking, BookingListItem } from "@/lib/api";
import { Button, ErrorBlock, ListSkeleton, Badge } from "@/components/ui";

// ── Statut helpers ──
const STATUS_LABEL: Record<string, string> = {
  pending: "En attente",
  link_sent: "Lien envoyé",
  link_failed: "Échec envoi",
  link_opened: "Lien ouvert",
  identity_verified: "ID vérifiée",
  signed: "Signé",
  completed: "Terminé",
  expired: "Expiré",
  cancelled: "Annulé",
};

const STATUS_BADGE: Record<string, string> = {
  pending: "bg-brass/10 text-brass-dark ring-1 ring-brass/20",
  link_sent: "bg-verde-mist text-verde-dark ring-1 ring-verde/20",
  link_failed: "bg-clay-mist text-clay-dark ring-1 ring-clay/20",
  link_opened: "bg-brass/8 text-brass-dark ring-1 ring-brass/15",
  identity_verified: "bg-verde-mist text-verde-dark ring-1 ring-verde/20",
  signed: "bg-brass/8 text-brass-dark ring-1 ring-brass/15",
  completed: "bg-verde/10 text-verde ring-1 ring-verde/20",
  expired: "bg-clay-mist text-clay-dark ring-1 ring-clay/20",
  cancelled: "bg-stone text-ink/40 ring-1 ring-stone-dark/30",
};

// Libellés de delivery_status
const DELIVERY_LABEL: Record<string, string> = {
  email_sent: "Par email",
  email_resent: "Renvoyé par email",
  email_failed: "Échec email",
  sent: "Par WhatsApp",
  resent: "Renvoyé par WhatsApp",
  failed: "Échec d'envoi",
};

function formatDate(dateStr: string | null | undefined): string {
  if (!dateStr) return "";
  return new Date(dateStr).toLocaleDateString("fr-FR", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function formatTime(dateStr: string | null | undefined): string {
  if (!dateStr) return "";
  return new Date(dateStr).toLocaleTimeString("fr-FR", {
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function DashboardHome() {
  // ── Residence filter ──
  const RESIDENCES = ["Salamanca 1", "Salamanca 2"] as const;
  const [selectedResidence, setSelectedResidence] = useState<string>("");

  // ── Booking creation form ──
  const [apartments, setApartments] = useState<Apartment[]>([]);
  const [roomId, setRoomId] = useState("");
  const [accessCode, setAccessCode] = useState("");
  const [guestName, setGuestName] = useState("");
  const [guestPhone, setGuestPhone] = useState("");
  const [guestEmail, setGuestEmail] = useState("");
  const [guestCount, setGuestCount] = useState(1);

  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  // ── Recent bookings ──
  const [bookings, setBookings] = useState<BookingListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  // ── Copied feedback ──
  const [copiedBookingId, setCopiedBookingId] = useState<string | null>(null);

  async function handleCopyLink(url: string | null | undefined, bookingId: string) {
    if (!url) return;
    try {
      await navigator.clipboard.writeText(url);
      setCopiedBookingId(bookingId);
      setTimeout(() => setCopiedBookingId(null), 2000);
    } catch {
      // fallback pour http (non-https)
      const textarea = document.createElement("textarea");
      textarea.value = url;
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand("copy");
      document.body.removeChild(textarea);
      setCopiedBookingId(bookingId);
      setTimeout(() => setCopiedBookingId(null), 2000);
    }
  }

  // ── Active tab ──
  const [tab, setTab] = useState<"home" | "create" | "list" | "apartments">("home");

  // ── Apartment editing state ──
  const [selectedApartment, setSelectedApartment] = useState<Apartment | null>(null);
  const [showApartmentEdit, setShowApartmentEdit] = useState(false);
  const [savingApartment, setSavingApartment] = useState(false);
  const [apartmentError, setApartmentError] = useState<string | null>(null);

  const load = useCallback(() => {
    setLoading(true);
    setError(null);
    Promise.all([
      api.listApartments().catch(() => [] as Apartment[]),
      api.listBookings().catch(() => [] as BookingListItem[]),
    ])
      .then(([rooms, bookings]) => {
        setApartments(rooms);
        setBookings(bookings);
        setLastUpdated(new Date());
      })
      .catch(() => setError("Impossible de charger les données"))
      .finally(() => {
        setLoading(false);
        setRefreshing(false);
      });
  }, []);

  useEffect(load, [load]);

  // ── Computed stats ──
  const activeCount = bookings.filter(
    (b) => b.status !== "expired" && b.status !== "cancelled" && b.status !== "completed"
  ).length;
  const todayStr = new Date().toDateString();
  const todayBookings = bookings.filter((b) => {
    if (!b.created_at) return false;
    return new Date(b.created_at).toDateString() === todayStr;
  });
  const completedCount = bookings.filter((b) => b.status === "completed").length;
  const identityVerifiedCount = bookings.filter((b) => b.identity_verified).length;
  const recentBookings = [...bookings]
    .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
    .slice(0, 5);

  // Filtrer les appartements par résidence sélectionnée
  const filteredApartments = selectedResidence
    ? apartments.filter((a) => a.building_name === selectedResidence)
    : apartments;

  async function handleCreateBooking(e: React.FormEvent) {
    e.preventDefault();
    if (!roomId || !accessCode.trim() || !guestName.trim() || !guestPhone.trim() || !guestEmail.trim()) return;

    setCreating(true);
    setCreateError(null);
    try {
      await api.createBooking({
        room_id: roomId,
        access_code: accessCode.trim(),
        guest_name: guestName.trim(),
        guest_phone: guestPhone.trim(),
        guest_email: guestEmail.trim(),
        number_of_guests: guestCount,
      });
      // Reset form
      setRoomId("");
      setAccessCode("");
      setGuestName("");
      setGuestPhone("");
      setGuestEmail("");
      setGuestCount(1);
      setSelectedResidence("");
      // Refresh
      load();
      setTab("list");
    } catch (err) {
      setCreateError(
        err instanceof Error ? err.message : "Erreur lors de la création"
      );
    } finally {
      setCreating(false);
    }
  }

  async function handleResend(bookingId: string) {
    try {
      await api.resendBookingLink(bookingId);
      load();
    } catch {
      // ignore
    }
  }

  async function handleCancel(bookingId: string) {
    if (!confirm("Annuler cette réservation ? Le lien sera invalidé.")) return;
    try {
      await api.cancelBooking(bookingId);
      load();
    } catch {
      // ignore
    }
  }

  function handleEditApartment(apt: Apartment) {
    setSelectedApartment(apt);
    setApartmentError(null);
    setShowApartmentEdit(true);
  }

  async function handleSaveApartment(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedApartment) return;
    setSavingApartment(true);
    setApartmentError(null);
    try {
      const { id, ...rest } = selectedApartment;
      await api.updateApartment(id, rest as ApartmentUpdate);
      setShowApartmentEdit(false);
      setSelectedApartment(null);
      // Refresh apartments list
      const rooms = await api.listApartments().catch(() => [] as Apartment[]);
      setApartments(rooms);
    } catch (err) {
      setApartmentError(
        err instanceof Error ? err.message : "Erreur lors de la sauvegarde"
      );
    } finally {
      setSavingApartment(false);
    }
  }

  // ── Loading ──
  if (loading && !apartments.length && !bookings.length) {
    return (
      <div className="space-y-6 animate-reveal">
        <div className="h-8 bg-stone-dark/10 rounded-seal-sm w-48" />
        <ListSkeleton rows={4} />
      </div>
    );
  }

  // ── Error with no data ──
  if (error && !apartments.length && !bookings.length) {
    return (
      <div className="animate-reveal">
        <div className="bg-linen rounded-seal shadow-card p-10 text-center border border-stone/70">
          <ErrorBlock message={error} />
          <button
            onClick={load}
            className="mt-4 inline-flex items-center gap-2 bg-brass hover:bg-brass-dark text-linen px-6 py-2.5 rounded-seal text-sm font-medium transition-all"
          >
            Réessayer
          </button>
        </div>
      </div>
    );
  }

  // ── Main content ──
  return (
    <div className="space-y-6 animate-reveal max-w-3xl">
      {/* Tabs */}
      <div className="flex items-center gap-1 bg-stone rounded-seal-sm p-1 w-fit border border-stone-dark/20 flex-wrap">
        <button
          onClick={() => setTab("home")}
          className={`px-4 py-2 text-sm font-medium rounded-seal-sm transition-all ${
            tab === "home"
              ? "bg-linen text-ink shadow-card"
              : "text-ink/50 hover:text-ink"
          }`}
        >
          Accueil
        </button>
        <button
          onClick={() => setTab("create")}
          className={`px-4 py-2 text-sm font-medium rounded-seal-sm transition-all ${
            tab === "create"
              ? "bg-linen text-ink shadow-card"
              : "text-ink/50 hover:text-ink"
          }`}
        >
          + Nouvelle réservation
        </button>
        <button
          onClick={() => setTab("apartments")}
          className={`px-4 py-2 text-sm font-medium rounded-seal-sm transition-all ${
            tab === "apartments"
              ? "bg-linen text-ink shadow-card"
              : "text-ink/50 hover:text-ink"
          }`}
        >
          Appartements ({apartments.length})
        </button>
        <button
          onClick={() => setTab("list")}
          className={`px-4 py-2 text-sm font-medium rounded-seal-sm transition-all ${
            tab === "list"
              ? "bg-linen text-ink shadow-card"
              : "text-ink/50 hover:text-ink"
          }`}
        >
          Réservations ({bookings.length})
        </button>
      </div>

      {/* ────────── Tab: Accueil ────────── */}
      {tab === "home" && (
        <div className="space-y-6 animate-reveal">
          {/* Header */}
          <div className="flex items-center justify-between">
            <div>
              <h1 className="text-2xl lg:text-3xl font-display italic text-ink tracking-tight">
                Tableau de bord
              </h1>
              <p className="text-sm text-ink/50 mt-1">
                {formatDate(new Date().toISOString())}
              </p>
            </div>
            <button
              onClick={() => {
                setRefreshing(true);
                load();
              }}
              disabled={refreshing}
              className="w-8 h-8 rounded-seal-sm border border-stone-dark/30 bg-linen flex items-center justify-center text-ink/40 hover:text-brass hover:border-brass/30 transition-all disabled:opacity-50"
            >
              <svg className={`w-4 h-4 ${refreshing ? "animate-spin" : ""}`} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M16.023 9.348h4.992v-.001M2.985 19.644v-4.992m0 0h4.992m-4.993 0l3.181 3.183a8.25 8.25 0 0013.803-3.7M4.031 9.865a8.25 8.25 0 0113.803-3.7l3.181 3.182" />
              </svg>
            </button>
          </div>

          {/* Stats cards */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="bg-linen rounded-seal shadow-card border border-stone/70 p-4">
              <p className="text-xs font-medium text-ink/40 uppercase tracking-wider">Actives</p>
              <p className="text-2xl font-display italic text-brass mt-1">{activeCount}</p>
              <p className="text-xs text-ink/40 mt-0.5">réservation{activeCount !== 1 ? "s" : ""} en cours</p>
            </div>
            <div className="bg-linen rounded-seal shadow-card border border-stone/70 p-4">
              <p className="text-xs font-medium text-ink/40 uppercase tracking-wider">Aujourd&apos;hui</p>
              <p className="text-2xl font-display italic text-brass mt-1">{todayBookings.length}</p>
              <p className="text-xs text-ink/40 mt-0.5">créée{todayBookings.length !== 1 ? "s" : ""} aujourd&apos;hui</p>
            </div>
            <div className="bg-linen rounded-seal shadow-card border border-stone/70 p-4">
              <p className="text-xs font-medium text-ink/40 uppercase tracking-wider">ID vérifiée</p>
              <p className="text-2xl font-display italic text-verde mt-1">{identityVerifiedCount}</p>
              <p className="text-xs text-ink/40 mt-0.5">identité{identityVerifiedCount !== 1 ? "s" : ""} vérifiée{identityVerifiedCount !== 1 ? "s" : ""}</p>
            </div>
            <div className="bg-linen rounded-seal shadow-card border border-stone/70 p-4">
              <p className="text-xs font-medium text-ink/40 uppercase tracking-wider">Terminées</p>
              <p className="text-2xl font-display italic text-verde mt-1">{completedCount}</p>
              <p className="text-xs text-ink/40 mt-0.5">réservation{completedCount !== 1 ? "s" : ""} terminée{completedCount !== 1 ? "s" : ""}</p>
            </div>
          </div>

          {/* Quick actions */}
          <div>
            <h3 className="text-sm font-medium text-ink/60 uppercase tracking-wider mb-3">Actions rapides</h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <button
                onClick={() => setTab("create")}
                className="bg-linen rounded-seal shadow-card border border-stone/70 p-4 card-hover flex items-center gap-3 text-left"
              >
                <div className="w-10 h-10 rounded-seal-sm bg-brass/10 flex items-center justify-center shrink-0">
                  <svg className="w-5 h-5 text-brass" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M12 4.5v15m7.5-7.5h-15" />
                  </svg>
                </div>
                <div>
                  <p className="font-medium text-sm text-ink">Nouvelle réservation</p>
                  <p className="text-xs text-ink/40">Créez une réservation et envoyez le lien d&apos;accès</p>
                </div>
              </button>
              <button
                onClick={() => setTab("apartments")}
                className="bg-linen rounded-seal shadow-card border border-stone/70 p-4 card-hover flex items-center gap-3 text-left"
              >
                <div className="w-10 h-10 rounded-seal-sm bg-verde/10 flex items-center justify-center shrink-0">
                  <svg className="w-5 h-5 text-verde" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M3.75 6h16.5M3.75 12h16.5M3.75 18h16.5" />
                  </svg>
                </div>
                <div>
                  <p className="font-medium text-sm text-ink">Gérer les appartements</p>
                  <p className="text-xs text-ink/40">Modifiez les informations de vos {apartments.length} appartements</p>
                </div>
              </button>
            </div>
          </div>

          {/* Recent bookings */}
          <div>
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-sm font-medium text-ink/60 uppercase tracking-wider">Réservations récentes</h3>
              {bookings.length > 5 && (
                <button
                  onClick={() => setTab("list")}
                  className="text-xs text-brass font-medium hover:text-brass/70 transition-colors"
                >
                  Voir tout ({bookings.length})
                </button>
              )}
            </div>

            {recentBookings.length === 0 ? (
              <div className="bg-linen rounded-seal shadow-card p-8 text-center border border-stone/70">
                <div className="seal-ring w-14 h-14 mx-auto mb-3">
                  <svg className="w-7 h-7 text-brass/40" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                </div>
                <p className="text-ink/70 text-sm font-medium">Aucune réservation</p>
                <p className="text-ink/40 text-xs mt-1">Créez votre première réservation pour commencer.</p>
                <button
                  onClick={() => setTab("create")}
                  className="mt-3 inline-flex items-center gap-2 bg-brass hover:bg-brass-dark text-linen px-4 py-2 rounded-seal text-sm font-medium transition-all"
                >
                  + Nouvelle réservation
                </button>
              </div>
            ) : (
              <div className="space-y-2">
                {recentBookings.map((b) => {
                  const guestNameDisplay =
                    b.guest_first_name || b.guest_last_name
                      ? `${b.guest_first_name ?? ""} ${b.guest_last_name ?? ""}`.trim()
                      : null;
                  const badgeClass = STATUS_BADGE[b.status] || STATUS_BADGE.pending;

                  return (
                    <div
                      key={b.id}
                      className="bg-linen rounded-seal shadow-card p-3 border border-stone/70 card-hover flex items-center gap-3"
                    >
                      <div className="w-8 h-8 rounded-seal-sm bg-brass/10 flex items-center justify-center font-display text-xs text-brass-dark shrink-0">
                        {guestNameDisplay
                          ? guestNameDisplay.split(" ").map((n) => n[0]).join("").slice(0, 2).toUpperCase()
                          : "?"}
                      </div>
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="font-medium text-sm text-ink truncate">
                            {guestNameDisplay ?? b.guest_phone}
                          </span>
                          <span className="font-mono text-xs text-ink/40 bg-stone rounded-seal-sm px-1.5 py-0.5 shrink-0">
                            {b.room_number}
                          </span>
                        </div>
                        <div className="flex items-center gap-2 mt-0.5">
                          <span className={`text-[11px] font-medium font-mono px-1.5 py-0.5 rounded-seal-full ${badgeClass}`}>
                            {STATUS_LABEL[b.status] || b.status}
                          </span>
                          <span className="text-xs text-ink/30">
                            {b.created_at ? formatDate(b.created_at) : ""}
                          </span>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ────────── Tab: Create Booking ────────── */}
      {tab === "create" && (
        <form
          onSubmit={handleCreateBooking}
          className="bg-linen rounded-seal shadow-card border border-stone/70 p-6 space-y-5"
        >
          <div>
            <h2 className="text-lg font-display italic text-ink tracking-tight">
              Nouvelle réservation
            </h2>
            <p className="text-sm text-ink/50 mt-0.5">
              Remplissez les informations du client pour créer la réservation et
              envoyer le lien d&apos;accès par email (Resend).
            </p>
          </div>

          <div className="h-px bg-stone/60" />

          {/* ── Sélecteur de résidence (Salamanca 1 / Salamanca 2) ── */}
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="font-medium text-ink/70">Résidence</span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setSelectedResidence("");
                  setRoomId("");
                }}
                className={`px-4 py-2 text-sm font-medium rounded-seal-sm transition-all border ${
                  !selectedResidence
                    ? "bg-brass text-linen border-brass"
                    : "bg-linen text-ink/50 border-stone-dark/30 hover:border-brass/40"
                }`}
              >
                Toutes
              </button>
              {RESIDENCES.map((r) => (
                <button
                  key={r}
                  type="button"
                  onClick={() => {
                    setSelectedResidence(selectedResidence === r ? "" : r);
                    setRoomId("");
                  }}
                  className={`px-4 py-2 text-sm font-medium rounded-seal-sm transition-all border ${
                    selectedResidence === r
                      ? "bg-brass text-linen border-brass"
                      : "bg-linen text-ink/50 border-stone-dark/30 hover:border-brass/40"
                  }`}
                >
                  {r}
                </button>
              ))}
            </div>
          </label>

          {/* Appartement (filtré par résidence) */}
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="font-medium text-ink/70">Appartement *</span>
            <select
              value={roomId}
              onChange={(e) => setRoomId(e.target.value)}
              required
              className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
            >
              <option value="">
                {selectedResidence
                  ? `Sélectionner un appartement ${selectedResidence}...`
                  : "Sélectionner un appartement..."}
              </option>
              {filteredApartments
                .filter((a) => a.is_active)
                .map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.building_name ? `${a.building_name} — ` : ""}
                    App. {a.room_number}
                    {a.floor ? ` (Étage ${a.floor})` : ""}
                  </option>
                ))}
            </select>
          </label>

          {/* Code d'accès */}
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="font-medium text-ink/70">
              Code d&apos;accès (serrure connectée) *
            </span>
            <input
              value={accessCode}
              onChange={(e) => setAccessCode(e.target.value)}
              placeholder="ex. 1234#5678"
              required
              className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 font-mono bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
            />
          </label>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {/* Nom du client */}
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink/70">
                Nom du client *
              </span>
              <input
                value={guestName}
                onChange={(e) => setGuestName(e.target.value)}
                placeholder="Prénom et nom"
                required
                className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
              />
            </label>

            {/* Email (obligatoire — canal d'envoi principal) */}
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink/70">Email *</span>
              <input
                type="email"
                value={guestEmail}
                onChange={(e) => setGuestEmail(e.target.value)}
                placeholder="client@exemple.com"
                required
                className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
              />
            </label>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {/* Téléphone */}
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink/70">
                Téléphone du client *
              </span>
              <input
                type="tel"
                value={guestPhone}
                onChange={(e) => setGuestPhone(e.target.value)}
                placeholder="+33612345678"
                required
                className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
              />
            </label>

            {/* Nombre de voyageurs */}
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink/70">Voyageurs</span>
              <input
                type="number"
                min={1}
                value={guestCount}
                onChange={(e) => setGuestCount(Number(e.target.value))}
                className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
              />
            </label>
          </div>

          {createError && <ErrorBlock message={createError} />}

          {/* Submit */}
          <div className="flex items-center justify-end gap-3 pt-2">
            <Button
              type="submit"
              loading={creating}
              size="lg"
              icon={
                <svg
                  className="w-4 h-4"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                  strokeWidth={2}
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M6 12L3.269 3.126A59.768 59.768 0 0121.485 12 59.77 59.77 0 013.27 20.876L5.999 12zm0 0h7.5"
                  />
                </svg>
              }
            >
              {creating
                ? "Envoi en cours..."
                : "Envoyer le lien par email"}
            </Button>
          </div>
        </form>
      )}

      {/* ────────── Tab: Bookings List ────────── */}
      {tab === "list" && (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <p className="text-sm text-ink/50">
              {bookings.length} réservation
              {bookings.length !== 1 ? "s" : ""}
              {lastUpdated && (
                <span className="ml-2 text-xs">
                  — mis à jour {formatTime(lastUpdated.toISOString())}
                </span>
              )}
            </p>
            <button
              onClick={() => {
                setRefreshing(true);
                load();
              }}
              disabled={refreshing}
              className="w-8 h-8 rounded-seal-sm border border-stone-dark/30 bg-linen flex items-center justify-center text-ink/40 hover:text-brass hover:border-brass/30 transition-all disabled:opacity-50"
            >
              <svg
                className={`w-4 h-4 ${refreshing ? "animate-spin" : ""}`}
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={2}
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M16.023 9.348h4.992v-.001M2.985 19.644v-4.992m0 0h4.992m-4.993 0l3.181 3.183a8.25 8.25 0 0013.803-3.7M4.031 9.865a8.25 8.25 0 0113.803-3.7l3.181 3.182"
                />
              </svg>
            </button>
          </div>

          {bookings.length === 0 ? (
            <div className="bg-linen rounded-seal shadow-card p-10 text-center border border-stone/70">
              <div className="seal-ring w-16 h-16 mx-auto mb-4">
                <svg
                  className="w-8 h-8 text-brass/40"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                  strokeWidth={1.2}
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
                  />
                </svg>
              </div>
              <p className="text-ink/70 text-sm font-medium">
                Aucune réservation
              </p>
              <p className="text-ink/40 text-xs mt-1">
                Créez votre première réservation depuis l&apos;onglet Nouvelle
                réservation.
              </p>
              <button
                onClick={() => setTab("create")}
                className="mt-4 inline-flex items-center gap-2 bg-brass hover:bg-brass-dark text-linen px-5 py-2.5 rounded-seal text-sm font-medium transition-all"
              >
                + Nouvelle réservation
              </button>
            </div>
          ) : (
            bookings.map((b, idx) => {
              const guestNameDisplay =
                b.guest_first_name || b.guest_last_name
                  ? `${b.guest_first_name ?? ""} ${b.guest_last_name ?? ""}`.trim()
                  : null;
              const badgeClass =
                STATUS_BADGE[b.status] || STATUS_BADGE.pending;

              return (
                <div
                  key={b.id}
                  className="bg-linen rounded-seal shadow-card p-4 border border-stone/70 card-hover"
                  style={{
                    animation: `rise 0.3s ease-out ${idx * 40}ms both`,
                  }}
                >
                  <div className="flex items-start gap-4">
                    {/* Avatar */}
                    <div className="w-10 h-10 rounded-seal-sm bg-brass/10 flex items-center justify-center font-display text-sm text-brass-dark shrink-0">
                      {guestNameDisplay
                        ? guestNameDisplay
                            .split(" ")
                            .map((n) => n[0])
                            .join("")
                            .slice(0, 2)
                            .toUpperCase()
                        : "?"}
                    </div>

                    <div className="flex-1 min-w-0">
                      {/* Header row */}
                      <div className="flex items-center gap-2 flex-wrap">
                        <p className="font-medium text-sm text-ink truncate">
                          {guestNameDisplay ?? b.guest_phone}
                        </p>
                        <span className="font-mono text-xs text-ink/40 bg-stone rounded-seal-sm px-1.5 py-0.5 shrink-0">
                          {b.room_number}
                        </span>
                        <span
                          className={`text-[11px] font-mono font-semibold px-2 py-0.5 rounded-seal-full ${badgeClass}`}
                        >
                          {STATUS_LABEL[b.status] || b.status}
                        </span>
                      </div>

                      {/* Details */}
                      <div className="flex items-center gap-3 mt-1.5 text-xs text-ink/40">
                        <span>{b.guest_phone}</span>
                      </div>

                      {/* Delivery info */}
                      {b.sent_at && (
                        <p className="text-xs text-ink/30 mt-1">
                          Envoyé {formatDate(b.sent_at)}
                          {b.delivery_status && (
                            <> — {DELIVERY_LABEL[b.delivery_status] || b.delivery_status}</>
                          )}
                        </p>
                      )}

                      {/* Status badges */}
                      <div className="flex items-center gap-2 mt-2">
                        {b.identity_verified && (
                          <Badge variant="success" size="sm">
                            ✓ ID vérifiée
                          </Badge>
                        )}
                        {b.signed && (
                          <Badge variant="success" size="sm">
                            ✓ Signé
                          </Badge>
                        )}
                      </div>
                    </div>

                    {/* Actions (only for cancellable statuses) */}
                    {(b.status === "pending" ||
                      b.status === "link_sent" ||
                      b.status === "link_failed" ||
                      b.status === "link_opened") && (
                      <div className="flex items-center gap-2 shrink-0">
                        {b.booking_url && (
                          <button
                            onClick={() => handleCopyLink(b.booking_url, b.id)}
                            className="text-xs font-medium transition-colors flex items-center gap-1 px-2 py-1 rounded-seal-sm border border-stone-dark/30 hover:border-brass/40 hover:text-brass"
                          >
                            {copiedBookingId === b.id ? (
                              <>✓ Copié</>
                            ) : (
                              <>
                                <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                                  <path strokeLinecap="round" strokeLinejoin="round" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                                </svg>
                                Copier le lien
                              </>
                            )}
                          </button>
                        )}
                        <button
                          onClick={() => handleResend(b.id)}
                          className="text-xs text-brass font-medium hover:text-brass/70 transition-colors"
                        >
                          Renvoyer
                        </button>
                        <button
                          onClick={() => handleCancel(b.id)}
                          className="text-xs text-clay-dark font-medium hover:text-clay/70 transition-colors"
                        >
                          Annuler
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>
      )}

      {/* ────────── Tab: Apartments Management ────────── */}
      {tab === "apartments" && (
        <div className="space-y-4">
          {/* Residence filter */}
          <div className="flex items-center gap-2 flex-wrap">
            <button
              type="button"
              onClick={() => setSelectedApartment(null)}
              className={`px-4 py-2 text-sm font-medium rounded-seal-sm transition-all border ${
                !selectedApartment || !showApartmentEdit
                  ? "bg-brass text-linen border-brass"
                  : "bg-linen text-ink/50 border-stone-dark/30 hover:border-brass/40"
              }`}
            >
              Tous les appartements
            </button>
            {RESIDENCES.map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => {
                  setSelectedResidence(selectedResidence === r ? "" : r);
                }}
                className={`px-4 py-2 text-sm font-medium rounded-seal-sm transition-all border ${
                  selectedResidence === r
                    ? "bg-brass text-linen border-brass"
                    : "bg-linen text-ink/50 border-stone-dark/30 hover:border-brass/40"
                }`}
              >
                {r}
              </button>
            ))}
          </div>

          {/* Apartment cards */}
          {filteredApartments.length === 0 ? (
            <div className="bg-linen rounded-seal shadow-card p-10 text-center border border-stone/70">
              <p className="text-ink/70 text-sm font-medium">
                Aucun appartement trouvé
              </p>
              <p className="text-ink/40 text-xs mt-1">
                Aucun appartement dans cette résidence.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {filteredApartments.map((apt) => (
                <div
                  key={apt.id}
                  className="bg-linen rounded-seal shadow-card border border-stone/70 p-4 card-hover"
                >
                  <div className="flex items-start justify-between mb-3">
                    <div>
                      <span className="font-mono text-xs text-ink/40 bg-stone rounded-seal-sm px-1.5 py-0.5">
                        {apt.building_name ? `${apt.building_name}` : ""} App. {apt.room_number}
                      </span>
                      {apt.floor && (
                        <span className="ml-1.5 text-xs text-ink/30">
                          Étage {apt.floor}
                        </span>
                      )}
                    </div>
                    <button
                      onClick={() => {
                        setSelectedApartment(apt);
                        setShowApartmentEdit(true);
                      }}
                      className="text-xs text-brass font-medium hover:text-brass/70 transition-colors"
                    >
                      Modifier
                    </button>
                  </div>

                  <div className="space-y-1.5 text-xs text-ink/50">
                    {apt.address && (
                      <p className="flex items-center gap-1.5 truncate">
                        <svg className="w-3.5 h-3.5 shrink-0 text-ink/30" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                          <path strokeLinecap="round" strokeLinejoin="round" d="M15 10.5a3 3 0 11-6 0 3 3 0 016 0z" />
                          <path strokeLinecap="round" strokeLinejoin="round" d="M19.5 10.5c0 7.142-7.5 11.25-7.5 11.25S4.5 17.642 4.5 10.5a7.5 7.5 0 1115 0z" />
                        </svg>
                        {apt.address}
                      </p>
                    )}
                    <div className="flex items-center gap-3">
                      {apt.checkin_time && (
                        <span>Arrivée {apt.checkin_time}</span>
                      )}
                      {apt.checkout_time && (
                        <span>Départ {apt.checkout_time}</span>
                      )}
                    </div>
                    {apt.wifi_name && (
                      <p className="flex items-center gap-1.5 truncate">
                        <svg className="w-3.5 h-3.5 shrink-0 text-ink/30" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                          <path strokeLinecap="round" strokeLinejoin="round" d="M8.288 15.038a5.25 5.25 0 017.424 0M5.106 11.856c3.807-3.808 9.98-3.808 13.788 0M1.924 8.674c5.565-5.565 14.587-5.565 20.152 0M12.53 18.22l-.53.53-.53-.53a.75.75 0 011.06 0z" />
                        </svg>
                        {apt.wifi_name}{apt.wifi_password ? ` • ${apt.wifi_password}` : ""}
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-2 mt-2.5 pt-2.5 border-t border-stone/60">
                    {apt.parking_info && (
                      <span className="text-[11px] font-medium text-ink/40 bg-stone rounded-seal-sm px-2 py-0.5">{apt.parking_info}</span>
                    )}
                    {apt.requires_identity_scan && (
                      <span className="text-[11px] font-medium text-verde/50 bg-verde/5 rounded-seal-sm px-2 py-0.5">Scan ID</span>
                    )}
                    {apt.requires_signature && (
                      <span className="text-[11px] font-medium text-brass/50 bg-brass/5 rounded-seal-sm px-2 py-0.5">Signature</span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* ── Edit Modal / Slide-over ── */}
          {showApartmentEdit && selectedApartment && (
            <div className="fixed inset-0 z-50 flex items-start justify-center pt-12 pb-12 overflow-y-auto bg-ink/30 backdrop-blur-sm animate-reveal">
              <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 w-full max-w-lg mx-4 overflow-y-auto max-h-[calc(100vh-6rem)]">
                <form onSubmit={handleSaveApartment} className="p-6 space-y-4">
                  <div className="flex items-center justify-between mb-2">
                    <h3 className="text-lg font-display italic text-ink tracking-tight">
                      App. {selectedApartment.room_number}
                    </h3>
                    <button
                      type="button"
                      onClick={() => setShowApartmentEdit(false)}
                      className="w-8 h-8 rounded-seal-sm border border-stone-dark/30 flex items-center justify-center text-ink/40 hover:text-ink hover:border-ink/40 transition-all"
                    >
                      <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                        <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                      </svg>
                    </button>
                  </div>

                  <div className="h-px bg-stone/60" />

                  {/* Building & Floor */}
                  <div className="grid grid-cols-2 gap-3">
                    <label className="flex flex-col gap-1 text-sm">
                      <span className="font-medium text-ink/70">Résidence</span>
                      <select
                        value={selectedApartment.building_name ?? ""}
                        onChange={(e) => setSelectedApartment({...selectedApartment, building_name: e.target.value || null})}
                        className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                      >
                        <option value="">—</option>
                        <option value="Salamanca 1">Salamanca 1</option>
                        <option value="Salamanca 2">Salamanca 2</option>
                      </select>
                    </label>
                    <label className="flex flex-col gap-1 text-sm">
                      <span className="font-medium text-ink/70">Étage</span>
                      <input
                        value={selectedApartment.floor ?? ""}
                        onChange={(e) => setSelectedApartment({...selectedApartment, floor: e.target.value || null})}
                        className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                      />
                    </label>
                  </div>

                  {/* Times */}
                  <div className="grid grid-cols-2 gap-3">
                    <label className="flex flex-col gap-1 text-sm">
                      <span className="font-medium text-ink/70">Heure d'arrivée</span>
                      <input
                        value={selectedApartment.checkin_time ?? ""}
                        onChange={(e) => setSelectedApartment({...selectedApartment, checkin_time: e.target.value || null})}
                        placeholder="ex. 15:00"
                        className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                      />
                    </label>
                    <label className="flex flex-col gap-1 text-sm">
                      <span className="font-medium text-ink/70">Heure de départ</span>
                      <input
                        value={selectedApartment.checkout_time ?? ""}
                        onChange={(e) => setSelectedApartment({...selectedApartment, checkout_time: e.target.value || null})}
                        placeholder="ex. 11:00"
                        className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                      />
                    </label>
                  </div>

                  {/* Adresse & Maps */}
                  <label className="flex flex-col gap-1 text-sm">
                    <span className="font-medium text-ink/70">Adresse</span>
                    <input
                      value={selectedApartment.address ?? ""}
                      onChange={(e) => setSelectedApartment({...selectedApartment, address: e.target.value || null})}
                      className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                    />
                  </label>
                  <label className="flex flex-col gap-1 text-sm">
                    <span className="font-medium text-ink/70">Lien Google Maps</span>
                    <input
                      value={selectedApartment.google_maps_url ?? ""}
                      onChange={(e) => setSelectedApartment({...selectedApartment, google_maps_url: e.target.value || null})}
                      placeholder="https://maps.google.com/..."
                      className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                    />
                  </label>

                  {/* Parking */}
                  <label className="flex flex-col gap-1 text-sm">
                    <span className="font-medium text-ink/70">Parking</span>
                    <input
                      value={selectedApartment.parking_info ?? ""}
                      onChange={(e) => setSelectedApartment({...selectedApartment, parking_info: e.target.value || null})}
                      placeholder="ex. Place n°12, parking souterrain"
                      className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                    />
                  </label>

                  {/* WiFi */}
                  <div className="grid grid-cols-2 gap-3">
                    <label className="flex flex-col gap-1 text-sm">
                      <span className="font-medium text-ink/70">WiFi — Nom</span>
                      <input
                        value={selectedApartment.wifi_name ?? ""}
                        onChange={(e) => setSelectedApartment({...selectedApartment, wifi_name: e.target.value || null})}
                        className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                      />
                    </label>
                    <label className="flex flex-col gap-1 text-sm">
                      <span className="font-medium text-ink/70">WiFi — Mot de passe</span>
                      <input
                        value={selectedApartment.wifi_password ?? ""}
                        onChange={(e) => setSelectedApartment({...selectedApartment, wifi_password: e.target.value || null})}
                        className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                      />
                    </label>
                  </div>

                  {/* Règlement intérieur */}
                  <label className="flex flex-col gap-1 text-sm">
                    <span className="font-medium text-ink/70">Règlement intérieur</span>
                    <textarea
                      value={selectedApartment.house_rules ?? ""}
                      onChange={(e) => setSelectedApartment({...selectedApartment, house_rules: e.target.value || null})}
                      rows={3}
                      className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                    />
                  </label>

                  {/* Instructions d'arrivée */}
                  <label className="flex flex-col gap-1 text-sm">
                    <span className="font-medium text-ink/70">Instructions d'arrivée</span>
                    <textarea
                      value={selectedApartment.arrival_instructions ?? ""}
                      onChange={(e) => setSelectedApartment({...selectedApartment, arrival_instructions: e.target.value || null})}
                      rows={2}
                      className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                    />
                  </label>

                  {/* Guide de la résidence */}
                  <label className="flex flex-col gap-1 text-sm">
                    <span className="font-medium text-ink/70">Guide de la résidence</span>
                    <textarea
                      value={selectedApartment.residence_guide ?? ""}
                      onChange={(e) => setSelectedApartment({...selectedApartment, residence_guide: e.target.value || null})}
                      rows={2}
                      className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                    />
                  </label>

                  {/* Options */}
                  <div className="flex items-center gap-4 pt-2">
                    <label className="flex items-center gap-2 text-sm cursor-pointer">
                      <input
                        type="checkbox"
                        checked={selectedApartment.requires_identity_scan}
                        onChange={(e) => setSelectedApartment({...selectedApartment, requires_identity_scan: e.target.checked})}
                        className="rounded border-stone-dark/40 text-brass focus:ring-brass/20"
                      />
                      <span className="text-ink/70">Scan d'identité obligatoire</span>
                    </label>
                    <label className="flex items-center gap-2 text-sm cursor-pointer">
                      <input
                        type="checkbox"
                        checked={selectedApartment.requires_signature}
                        onChange={(e) => setSelectedApartment({...selectedApartment, requires_signature: e.target.checked})}
                        className="rounded border-stone-dark/40 text-brass focus:ring-brass/20"
                      />
                      <span className="text-ink/70">Signature obligatoire</span>
                    </label>
                  </div>

                  {apartmentError && <ErrorBlock message={apartmentError} />}

                  {/* Action buttons */}
                  <div className="flex items-center justify-end gap-3 pt-2">
                    <button
                      type="button"
                      onClick={() => setShowApartmentEdit(false)}
                      className="text-sm text-ink/60 border border-stone-dark/30 rounded-seal-sm px-5 py-2.5 hover:bg-stone transition-all"
                    >
                      Annuler
                    </button>
                    <Button
                      type="submit"
                      loading={savingApartment}
                      size="sm"
                    >
                      {savingApartment ? "Sauvegarde..." : "Enregistrer"}
                    </Button>
                  </div>
                </form>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
