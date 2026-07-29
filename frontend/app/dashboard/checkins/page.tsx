"use client";

import { useEffect, useState } from "react";
import { api, BookingListItem } from "@/lib/api";
import { Badge, ListSkeleton, ErrorBlock } from "@/components/ui";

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

const STATUS_BADGE: Record<
  string,
  { variant: "success" | "warning" | "error" | "info"; label: string }
> = {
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

export default function BookingsPage() {
  const [bookings, setBookings] = useState<BookingListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  function load() {
    setLoading(true);
    setError(null);
    api
      .listBookings()
      .then(setBookings)
      .catch(() => setError("Impossible de charger les réservations"))
      .finally(() => setLoading(false));
  }

  useEffect(load, []);

  async function handleResend(bookingId: string) {
    try {
      await api.resendBookingLink(bookingId);
      load();
    } catch (err) {
      setError("Impossible de renvoyer le lien");
    }
  }

  async function handleCancel(bookingId: string) {
    if (!confirm("Annuler cette réservation ? Le lien sera invalidé.")) return;
    try {
      await api.cancelBooking(bookingId);
      load();
    } catch {
      setError("Impossible d'annuler la réservation");
    }
  }

  const activeCount = bookings.filter(
    (b) =>
      b.status !== "expired" &&
      b.status !== "cancelled" &&
      b.status !== "completed"
  ).length;

  return (
    <div className="max-w-3xl animate-reveal space-y-6">
      {/* Header */}
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl lg:text-3xl font-display italic text-ink tracking-tight">
            Réservations
          </h1>
          <p className="concierge-label mt-1">
            {bookings.length} réservation{bookings.length !== 1 ? "s" : ""}
            {activeCount > 0 &&
              ` · ${activeCount} active${activeCount !== 1 ? "s" : ""}`}
          </p>
        </div>
      </div>

      {error && <ErrorBlock message={error} />}

      {/* Bookings list */}
      <div className="space-y-3">
        {loading ? (
          <ListSkeleton rows={4} />
        ) : bookings.length === 0 ? (
          <div className="bg-linen rounded-seal shadow-card p-10 text-center border border-stone/70">
            <div className="seal-ring w-16 h-16 mx-auto mb-4">
              <svg className="w-8 h-8 text-brass/40" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
            </div>
            <p className="text-ink/70 text-sm font-medium">Aucune réservation</p>
            <p className="text-ink/40 text-xs mt-1">
              Créez une réservation depuis le tableau de bord pour
              commencer.
            </p>
          </div>
        ) : (
          bookings.map((b, idx) => {
            const guestName =
              b.guest_first_name || b.guest_last_name
                ? `${b.guest_first_name ?? ""} ${b.guest_last_name ?? ""}`.trim()
                : null;
            const badge = STATUS_BADGE[b.status] || STATUS_BADGE.pending;

            return (
              <div
                key={b.id}
                className="bg-linen rounded-seal shadow-card p-4 card-hover border border-stone/70"
                style={{ animation: `rise 0.4s ease-out ${idx * 50}ms both` }}
              >
                <div className="flex items-start gap-4">
                  {/* Avatar initials */}
                  <div className="w-10 h-10 rounded-seal-sm bg-brass/10 flex items-center justify-center font-display text-sm text-brass-dark shrink-0">
                    {guestName
                      ? guestName
                          .split(" ")
                          .map((n) => n[0])
                          .join("")
                          .slice(0, 2)
                          .toUpperCase()
                      : "?"}
                  </div>

                  <div className="flex-1 min-w-0">
                    {/* Header */}
                    <div className="flex items-center gap-2 flex-wrap">
                      <p className="font-medium text-sm text-ink truncate">
                        {guestName ?? b.guest_phone}
                      </p>
                      <span className="font-mono text-xs text-ink/40 bg-stone rounded-seal-sm px-1.5 py-0.5 shrink-0">
                        {b.room_number}
                      </span>
                      <Badge variant={badge.variant} size="sm">
                        {badge.label}
                      </Badge>
                    </div>

                    {/* Details */}
                    <div className="flex items-center gap-3 mt-1.5 text-xs text-ink/40 flex-wrap">
                      <span>{b.guest_phone}</span>
                    </div>

                    {/* Code */}
                    <div className="flex items-center gap-2 mt-1.5">
                      <span className="font-mono text-sm text-brass font-semibold tracking-wider">
                        Code: {b.access_code}
                      </span>
                    </div>

                    {/* Delivery info */}
                    {b.sent_at && (
                      <p className="text-xs text-ink/30 mt-1">
                        Envoyé {formatDate(b.sent_at)}{" "}
                        {formatTime(b.sent_at)}
                        {b.delivery_status &&
                          ` — ${b.delivery_status}`}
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

                  {/* Actions for active bookings */}
                  {(b.status === "pending" ||
                    b.status === "link_sent" ||
                    b.status === "link_failed" ||
                    b.status === "link_opened") && (
                    <div className="flex flex-col items-end gap-2 shrink-0">
                      <button
                        onClick={() => handleResend(b.id)}
                        className="text-xs text-brass font-medium hover:text-brass/70 transition-colors"
                      >
                        Renvoyer le lien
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
    </div>
  );
}
