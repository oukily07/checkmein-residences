"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, BookingDetail, BookingStatus } from "@/lib/api";
import { Badge, Button, ListSkeleton } from "@/components/ui";
import { useI18n } from "@/lib/i18n/I18nProvider";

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

const STATUS_BADGE: Record<string, { variant: "success" | "warning" | "error" | "info"; label: string }> = {
  pending: { variant: "warning", label: "En attente" },
  link_sent: { variant: "info", label: "Lien envoyé" },
  link_failed: { variant: "error", label: "Échec envoi" },
  link_opened: { variant: "info", label: "Lien ouvert" },
  identity_verified: { variant: "info", label: "ID vérifiée" },
  signed: { variant: "info", label: "Signé" },
  completed: { variant: "success", label: "Terminé" },
  expired: { variant: "error", label: "Expiré" },
  cancelled: { variant: "error", label: "Annulé" },
};

// Canal de livraison réel du lien (WhatsApp principal, email repli) —
// delivery_status est posé par le backend.
const DELIVERY_LABEL: Record<string, string> = {
  whatsapp_sent: "WhatsApp",
  whatsapp_resent: "WhatsApp (renvoyé)",
  email_sent: "Email (repli)",
  email_resent: "Email (renvoyé)",
  email_failed: "Échec",
};

function formatDate(dateStr: string | null | undefined, locale: string): string {
  if (!dateStr) return "";
  return new Date(dateStr).toLocaleDateString(locale, {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

// Date seule "YYYY-MM-DD" (input type="date") → date lisible. On ajoute
// T00:00:00 pour éviter le décalage de fuseau lors du parsing.
function formatDay(dateStr: string | null | undefined, locale: string): string {
  if (!dateStr) return "";
  const d = new Date(`${dateStr}T00:00:00`);
  if (Number.isNaN(d.getTime())) return dateStr;
  return d.toLocaleDateString(locale, { day: "numeric", month: "short", year: "numeric" });
}

const STATUS_ORDER: BookingStatus[] = [
  "pending",
  "link_sent",
  "link_opened",
  "identity_verified",
  "signed",
  "completed",
];

function isActive(b: BookingDetail): boolean {
  return !["expired", "cancelled", "completed"].includes(b.status);
}

function TimelineStep({
  status,
  currentStatus,
  label,
  date,
}: {
  status: BookingStatus;
  currentStatus: BookingStatus;
  label: string;
  date?: string | null;
}) {
  const { locale } = useI18n();
  const currentIdx = STATUS_ORDER.indexOf(currentStatus);
  const stepIdx = STATUS_ORDER.indexOf(status);
  const done = currentIdx >= stepIdx;
  const active = currentStatus === status;

  return (
    <div className="flex items-start gap-3 py-2">
      <div className="flex flex-col items-center">
        <div
          className={`w-5 h-5 rounded-full border-2 flex items-center justify-center shrink-0 transition-all ${
            done
              ? "bg-brass border-brass text-linen"
              : "border-stone-dark/40 bg-linen"
          }`}
        >
          {done && (
            <svg aria-hidden="true" className="w-2.5 h-2.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M4.5 12.75l6 6 9-13.5" />
            </svg>
          )}
        </div>
        {stepIdx < STATUS_ORDER.length - 1 && (
          <div className={`w-0.5 h-6 ${done ? "bg-brass/40" : "bg-stone-dark/20"}`} />
        )}
      </div>
      <div className="flex-1 min-w-0">
        <p className={`text-sm font-medium ${active ? "text-ink" : done ? "text-ink/70" : "text-ink/30"}`}>
          {label}
        </p>
        {date && (
          <p className="text-xs text-ink/40 mt-0.5">{formatDate(date, locale)}</p>
        )}
      </div>
    </div>
  );
}

export default function BookingDetailPage() {
  const params = useParams();
  const router = useRouter();
  const bookingId = params.id as string;
  const { locale } = useI18n();

  const [booking, setBooking] = useState<BookingDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionLoading, setActionLoading] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  // ── Édition ──
  const [showEdit, setShowEdit] = useState(false);
  const [editName, setEditName] = useState("");
  const [editPhone, setEditPhone] = useState("");
  const [editEmail, setEditEmail] = useState("");
  const [editCode, setEditCode] = useState("");
  const [editGuestCount, setEditGuestCount] = useState(1);
  const [editCheckinDate, setEditCheckinDate] = useState("");
  const [editCheckoutDate, setEditCheckoutDate] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);

  function load() {
    setLoading(true);
    setError(null);
    setActionError(null);
    api
      .getBooking(bookingId)
      .then(setBooking)
      .catch(() => setError("Impossible de charger les détails de la réservation"))
      .finally(() => setLoading(false));
  }

  useEffect(() => load(), [bookingId]);

  async function handleResend() {
    setActionLoading("resend");
    setActionError(null);
    try {
      await api.resendBookingLink(bookingId);
      load();
    } catch {
      setActionError("Impossible de renvoyer le lien");
    } finally {
      setActionLoading(null);
    }
  }

  async function handleCancel() {
    if (!confirm("Annuler cette réservation ? Le lien sera invalidé.")) return;
    setActionLoading("cancel");
    setActionError(null);
    try {
      await api.cancelBooking(bookingId);
      load();
    } catch {
      setActionError("Impossible d'annuler la réservation");
    } finally {
      setActionLoading(null);
    }
  }

  function openEdit() {
    if (!booking) return;
    const name = [booking.guest_first_name, booking.guest_last_name].filter(Boolean).join(" ");
    setEditName(name);
    setEditPhone(booking.guest_phone);
    setEditEmail(booking.guest_email ?? "");
    setEditCode(booking.access_code);
    setEditGuestCount(booking.number_of_guests);
    setEditCheckinDate(booking.checkin_date ?? "");
    setEditCheckoutDate(booking.checkout_date ?? "");
    setEditError(null);
    setShowEdit(true);
  }

  async function handleSaveEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!booking) return;
    setSavingEdit(true);
    setEditError(null);
    try {
      await api.updateBooking(booking.id, {
        guest_name: editName.trim(),
        guest_phone: editPhone.trim(),
        // Email optionnel : omis si vide (le backend garde l'ancien).
        ...(editEmail.trim() ? { guest_email: editEmail.trim() } : {}),
        access_code: editCode.trim(),
        number_of_guests: editGuestCount,
        // Dates effaçables : chaîne vide → null (la durée est recalculée côté backend)
        checkin_date: editCheckinDate || null,
        checkout_date: editCheckoutDate || null,
      });
      setShowEdit(false);
      load();
    } catch (err) {
      setEditError(err instanceof Error ? err.message : "Erreur lors de la modification");
    } finally {
      setSavingEdit(false);
    }
  }

  async function handleCopyLink() {
    if (!booking?.booking_url) return;
    try {
      await navigator.clipboard.writeText(booking.booking_url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = booking.booking_url;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  }

  // ── Loading ──
  if (loading) {
    return (
      <div className="space-y-6 animate-reveal">
        <ListSkeleton rows={6} />
      </div>
    );
  }

  // ── Error (seulement si le chargement initial échoue) ──
  if (!booking) {
    return (
      <div className="animate-reveal">
        <div className="bg-linen rounded-seal shadow-card p-10 text-center border border-stone/70">
          <p className="text-ink/70 text-sm font-medium">
            {error || "Réservation introuvable"}
          </p>
          <button
            onClick={() => router.push("/dashboard?view=reservations")}
            className="mt-4 inline-flex items-center gap-2 bg-brass hover:bg-brass-dark text-linen px-6 py-2.5 rounded-seal text-sm font-medium transition-all"
          >
            Retour au tableau de bord
          </button>
        </div>
      </div>
    );
  }

  const badge = STATUS_BADGE[booking.status] || STATUS_BADGE.pending;
  const guestName = [booking.guest_first_name, booking.guest_last_name]
    .filter(Boolean)
    .join(" ");

  return (
    <div className="animate-reveal space-y-6">
      {/* ── Navigation ── */}
      <button
        onClick={() => router.push("/dashboard?view=reservations")}
        className="inline-flex items-center gap-1.5 text-xs text-ink/40 hover:text-brass transition-colors"
      >
        <svg aria-hidden="true" className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
          <path strokeLinecap="round" strokeLinejoin="round" d="M10.5 19.5L3 12m0 0l7.5-7.5M3 12h18" />
        </svg>
        Retour au tableau de bord
      </button>

      {/* ── Header ── */}
      <div className="bg-linen rounded-seal shadow-card border border-stone/70 p-6">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex items-center gap-3 flex-wrap">
              <h1 className="text-xl lg:text-2xl font-display italic text-ink tracking-tight truncate">
                {guestName || booking.guest_phone}
              </h1>
              <Badge variant={badge.variant} size="sm">{badge.label}</Badge>
            </div>
            <p className="text-sm text-ink/50 mt-1">
              App. {booking.room_number}
              {booking.building_name && <> · {booking.building_name}</>}
              {booking.floor && <> · Étage {booking.floor}</>}
            </p>
            <p className="text-xs text-ink/30 mt-0.5">
              Créée le {formatDate(booking.created_at, locale)}
            </p>
          </div>

          {/* Actions */}
          {isActive(booking) && (
            <div className="flex items-center gap-2 shrink-0">
              {booking.booking_url && (
                <button
                  onClick={handleCopyLink}
                  className="text-xs font-medium transition-colors flex items-center gap-1 px-3 py-1.5 rounded-seal-sm border border-stone-dark/30 hover:border-brass/40 hover:text-brass"
                >
                  {copied ? (
                    <>✓ Lien copié</>
                  ) : (
                    <>
                      <svg aria-hidden="true" className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                        <path strokeLinecap="round" strokeLinejoin="round" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                      </svg>
                      Copier le lien
                    </>
                  )}
                </button>
              )}
              <Button
                onClick={openEdit}
                size="sm"
                variant="secondary"
              >
                Modifier
              </Button>
              <Button
                onClick={handleResend}
                loading={actionLoading === "resend"}
                size="sm"
                variant="secondary"
              >
                Renvoyer le lien
              </Button>
              <Button
                onClick={handleCancel}
                loading={actionLoading === "cancel"}
                size="sm"
                variant="danger"
              >
                Annuler
              </Button>
            </div>
          )}
        </div>
      </div>

      {/* ── Action error (ne remplace pas la page) ── */}
      {actionError && (
        <div className="bg-clay-mist border border-clay/20 rounded-seal-sm px-4 py-3 flex items-center gap-2">
          <svg aria-hidden="true" className="w-4 h-4 shrink-0 text-clay-dark" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z" />
          </svg>
          <p className="text-sm text-clay-dark flex-1">{actionError}</p>
          <button
            onClick={() => setActionError(null)}
            className="text-xs text-clay-dark/60 hover:text-clay-dark transition-colors"
          >
            Ignorer
          </button>
        </div>
      )}

      {/* ── Guest Info ── */}
      <div className="bg-linen rounded-seal shadow-card border border-stone/70 p-5">
        <h3 className="text-sm font-medium text-ink/60 uppercase tracking-wider mb-3">
          Client
        </h3>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm">
          <div>
            <dt className="text-ink/40 text-xs">Nom</dt>
            <dd className="font-medium text-ink mt-0.5">{guestName || "—"}</dd>
          </div>
          <div>
            <dt className="text-ink/40 text-xs">Téléphone</dt>
            <dd className="font-medium text-ink mt-0.5 font-mono">{booking.guest_phone}</dd>
          </div>
          <div>
            <dt className="text-ink/40 text-xs">Email</dt>
            <dd className="font-medium text-ink mt-0.5 truncate">{booking.guest_email || "—"}</dd>
          </div>
          <div>
            <dt className="text-ink/40 text-xs">Voyageurs</dt>
            <dd className="font-medium text-ink mt-0.5">{booking.number_of_guests}</dd>
          </div>
        </dl>
      </div>

      {/* ── Stay Dates ── */}
      <div className="bg-linen rounded-seal shadow-card border border-stone/70 p-5">
        <h3 className="text-sm font-medium text-ink/60 uppercase tracking-wider mb-3">
          Séjour
        </h3>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm">
          <div>
            <dt className="text-ink/40 text-xs">Arrivée</dt>
            <dd className="font-medium text-ink mt-0.5">
              {booking.checkin_date ? formatDay(booking.checkin_date, locale) : "—"}
            </dd>
          </div>
          <div>
            <dt className="text-ink/40 text-xs">Départ</dt>
            <dd className="font-medium text-ink mt-0.5">
              {booking.checkout_date ? formatDay(booking.checkout_date, locale) : "—"}
            </dd>
          </div>
          <div>
            <dt className="text-ink/40 text-xs">Durée</dt>
            <dd className="font-medium text-ink mt-0.5">
              {booking.stay_duration
                ? `${booking.stay_duration} nuit${booking.stay_duration > 1 ? "s" : ""}`
                : "—"}
            </dd>
          </div>
        </dl>
      </div>

      {/* ── Apartment Info ── */}
      <div className="bg-linen rounded-seal shadow-card border border-stone/70 p-5">
        <h3 className="text-sm font-medium text-ink/60 uppercase tracking-wider mb-3">
          Appartement
        </h3>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm">
          <div className="col-span-2">
            <dt className="text-ink/40 text-xs">Appartement</dt>
            <dd className="font-medium text-ink mt-0.5">
              {booking.building_name ? `${booking.building_name} — ` : ""}
              App. {booking.room_number}
              {booking.floor ? ` (Étage ${booking.floor})` : ""}
            </dd>
          </div>
          {booking.address && (
            <div className="col-span-2">
              <dt className="text-ink/40 text-xs">Adresse</dt>
              <dd className="font-medium text-ink mt-0.5">{booking.address}</dd>
            </div>
          )}
          <div>
            <dt className="text-ink/40 text-xs">Arrivée</dt>
            <dd className="font-medium text-ink mt-0.5">{booking.checkin_time || "—"}</dd>
          </div>
          <div>
            <dt className="text-ink/40 text-xs">Départ</dt>
            <dd className="font-medium text-ink mt-0.5">{booking.checkout_time || "—"}</dd>
          </div>
          {booking.parking_info && (
            <div className="col-span-2">
              <dt className="text-ink/40 text-xs">Parking</dt>
              <dd className="font-medium text-ink mt-0.5">{booking.parking_info}</dd>
            </div>
          )}
          {booking.wifi_name && (
            <div className="col-span-2">
              <dt className="text-ink/40 text-xs">WiFi</dt>
              <dd className="font-medium text-ink mt-0.5">
                {booking.wifi_name}
                {booking.wifi_password ? ` · ${booking.wifi_password}` : ""}
              </dd>
            </div>
          )}
        </dl>
      </div>

      {/* ── Access Code ── */}
      <div className="bg-linen rounded-seal shadow-card border border-stone/70 p-5">
        <h3 className="text-sm font-medium text-ink/60 uppercase tracking-wider mb-3">
          Code d'accès
        </h3>
        <div className="flex items-center gap-3">
          <code className="font-mono text-lg text-brass font-semibold tracking-wider bg-brass/5 rounded-seal-sm px-4 py-2 border border-brass/10">
            {booking.access_code}
          </code>
          <button
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(booking.access_code);
              } catch { /* ignore */ }
            }}
            className="text-xs text-ink/40 hover:text-brass transition-colors"
          >
            Copier
          </button>
        </div>
      </div>

      {/* ── Identity Verification ── */}
      <div className="bg-linen rounded-seal shadow-card border border-stone/70 p-5">
        <h3 className="text-sm font-medium text-ink/60 uppercase tracking-wider mb-3">
          Pièce d'identité
        </h3>
        {booking.identity_verified ? (
          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <Badge variant="success" size="sm">✓ Vérifiée</Badge>
              {booking.identity_confirmed_at && (
                <span className="text-xs text-ink/40">
                  le {formatDate(booking.identity_confirmed_at, locale)}
                </span>
              )}
            </div>
            {booking.identity_doc_type && (
              <p className="text-sm text-ink/70">
                {booking.identity_doc_type === "passport" ? "Passeport" : "Carte d'identité"}
                {booking.identity_doc_number && <> · {booking.identity_doc_number}</>}
              </p>
            )}
          </div>
        ) : (
          <div className="flex items-center gap-2">
            <Badge variant="warning" size="sm">En attente</Badge>
            <span className="text-xs text-ink/40">
              Le client n'a pas encore scanné sa pièce d'identité
            </span>
          </div>
        )}
        {booking.signed && (
          <div className="flex items-center gap-2 mt-3 pt-3 border-t border-stone/60">
            <Badge variant="success" size="sm">✓ Signé</Badge>
            <span className="text-xs text-ink/40">Contrat signé électroniquement</span>
          </div>
        )}
      </div>

      {/* ── Delivery Info ── */}
      {booking.sent_at && (
        <div className="bg-linen rounded-seal shadow-card border border-stone/70 p-5">
          <h3 className="text-sm font-medium text-ink/60 uppercase tracking-wider mb-3">
            Envoi du lien
          </h3>
          <p className="text-sm text-ink/70">
            Envoyé le {formatDate(booking.sent_at, locale)}
            {booking.delivery_status && (
              <> · {DELIVERY_LABEL[booking.delivery_status] ?? booking.delivery_status}</>
            )}
          </p>
        </div>
      )}

      {/* ── Timeline ── */}
      <div className="bg-linen rounded-seal shadow-card border border-stone/70 p-5">
        <h3 className="text-sm font-medium text-ink/60 uppercase tracking-wider mb-3">
          Chronologie
        </h3>
        <div className="pl-1">
          <TimelineStep
            status="pending"
            currentStatus={booking.status}
            label="Réservation créée"
            date={booking.created_at}
          />
          {(booking.sent_at || STATUS_ORDER.indexOf(booking.status) >= 1) && (
            <TimelineStep
              status="link_sent"
              currentStatus={booking.status}
              label="Lien envoyé"
              date={booking.sent_at}
            />
          )}
          {STATUS_ORDER.indexOf(booking.status) >= 2 && (
            <TimelineStep
              status="link_opened"
              currentStatus={booking.status}
              label="Lien ouvert par le client"
            />
          )}
          {booking.identity_verified && (
            <TimelineStep
              status="identity_verified"
              currentStatus={booking.status}
              label="Pièce d'identité vérifiée"
              date={booking.identity_confirmed_at}
            />
          )}
          {booking.signed && (
            <TimelineStep
              status="signed"
              currentStatus={booking.status}
              label="Contrat signé"
            />
          )}
          {booking.status === "completed" && (
            <TimelineStep
              status="completed"
              currentStatus={booking.status}
              label="Check-in terminé"
            />
          )}
        </div>
      </div>

      {/* ── Edit Modal ── */}
      {showEdit && (
        <div className="fixed inset-0 z-50 flex items-start justify-center pt-12 pb-12 overflow-y-auto bg-ink/30 backdrop-blur-sm animate-reveal">
          <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 w-full max-w-lg mx-4 overflow-y-auto max-h-[calc(100vh-6rem)]">
            <form onSubmit={handleSaveEdit} className="p-6 space-y-4">
              <div className="flex items-center justify-between mb-2">
                <h3 className="text-lg font-display italic text-ink tracking-tight">
                  Modifier la réservation
                </h3>
                <button
                  type="button"
                  onClick={() => setShowEdit(false)}
                  className="w-8 h-8 rounded-seal-sm border border-stone-dark/30 flex items-center justify-center text-ink/40 hover:text-ink hover:border-ink/40 transition-all"
                  aria-label="Fermer"
                >
                  <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                  </svg>
                </button>
              </div>

              <div className="h-px bg-stone/60" />

              <label className="flex flex-col gap-1.5 text-sm">
                <span className="font-medium text-ink/70">Nom du client</span>
                <input
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  required
                  className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                />
              </label>

              <div className="grid grid-cols-2 gap-3">
                <label className="flex flex-col gap-1.5 text-sm">
                  <span className="font-medium text-ink/70">Téléphone</span>
                  <input
                    value={editPhone}
                    onChange={(e) => setEditPhone(e.target.value)}
                    required
                    className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                  />
                </label>
                <label className="flex flex-col gap-1.5 text-sm">
                  <span className="font-medium text-ink/70">Email (repli — optionnel)</span>
                  <input
                    type="email"
                    value={editEmail}
                    onChange={(e) => setEditEmail(e.target.value)}
                    className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                  />
                </label>
              </div>

              <label className="flex flex-col gap-1.5 text-sm">
                <span className="font-medium text-ink/70">
                  Code d'accès (serrure connectée)
                </span>
                <input
                  value={editCode}
                  onChange={(e) => setEditCode(e.target.value)}
                  required
                  className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 font-mono bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                />
              </label>

              <label className="flex flex-col gap-1.5 text-sm">
                <span className="font-medium text-ink/70">Nombre de voyageurs</span>
                <input
                  type="number"
                  min={1}
                  value={editGuestCount}
                  onChange={(e) => setEditGuestCount(Math.max(1, Number(e.target.value)))}
                  className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                />
              </label>

              <div className="grid grid-cols-2 gap-3">
                <label className="flex flex-col gap-1.5 text-sm">
                  <span className="font-medium text-ink/70">Arrivée</span>
                  <input
                    type="date"
                    value={editCheckinDate}
                    onChange={(e) => setEditCheckinDate(e.target.value)}
                    className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                  />
                </label>
                <label className="flex flex-col gap-1.5 text-sm">
                  <span className="font-medium text-ink/70">Départ</span>
                  <input
                    type="date"
                    value={editCheckoutDate}
                    onChange={(e) => setEditCheckoutDate(e.target.value)}
                    min={editCheckinDate || undefined}
                    className="border border-stone-dark/40 rounded-seal-sm px-3 py-2 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all text-sm"
                  />
                </label>
              </div>

              {editError && (
                <div className="bg-clay-mist text-clay-dark text-sm px-4 py-2.5 rounded-seal-sm border border-clay/20">
                  {editError}
                </div>
              )}

              <div className="flex items-center justify-end gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setShowEdit(false)}
                  className="text-sm text-ink/60 border border-stone-dark/30 rounded-seal-sm px-5 py-2.5 hover:bg-stone transition-all"
                >
                  Annuler
                </button>
                <Button
                  type="submit"
                  loading={savingEdit}
                  size="sm"
                >
                  {savingEdit ? "Sauvegarde..." : "Enregistrer"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
