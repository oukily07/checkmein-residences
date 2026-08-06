"use client";

import { useEffect, useState, useCallback, useRef, useMemo, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useDashboardSidebar } from "@/lib/dashboard-nav";
import { api, Apartment, ApartmentUpdate, Booking, BookingListItem, RoomOccupant } from "@/lib/api";
import { Skeleton, ListSkeleton } from "@/components/ui";
import { useI18n } from "@/lib/i18n/I18nProvider";
import { useReceptionSocket, CheckinCompletedPayload } from "@/lib/receptionSocket";

// ──────────────────────────────────────────────
//  Types & Constants
// ──────────────────────────────────────────────

type ViewSlug = "nouveau-client" | "reservations" | "appartements";

const VALID_VIEWS: ViewSlug[] = ["nouveau-client", "reservations", "appartements"];

// Reserved strictly for success/failure signal (dot only)
const STATUS_BADGE: Record<string, { label: string; dotColor: string; pulse?: boolean }> = {
  pending: { label: "En attente", dotColor: "bg-brass", pulse: true },
  link_sent: { label: "Lien envoyé", dotColor: "bg-brass", pulse: true },
  link_failed: { label: "Échec envoi", dotColor: "bg-clay" },
  link_opened: { label: "Lien ouvert", dotColor: "bg-brass", pulse: true },
  identity_verified: { label: "Identité vérifiée", dotColor: "bg-brass" },
  signed: { label: "Signé", dotColor: "bg-brass" },
  completed: { label: "Terminé", dotColor: "bg-verde" },
  expired: { label: "Expiré", dotColor: "bg-ink/30" },
  cancelled: { label: "Annulé", dotColor: "bg-clay" },
};

const DELIVERY_LABEL: Record<string, string> = {
  // Clés actuelles (canal principal WhatsApp) — posées par booking_service
  whatsapp_sent: "WhatsApp",
  whatsapp_resent: "WhatsApp (renvoyé)",
  email_sent: "Email (repli)",
  email_resent: "Email (renvoyé)",
  email_failed: "Échec",
  // Clés legacy (avant le pivot WhatsApp) — conservées pour les vieux checkins
  sent: "WhatsApp",
  resent: "WhatsApp (renvoyé)",
  failed: "Échec d'envoi",
};

function useFormatDate() {
  const { locale, t } = useI18n();
  return useCallback(
    (dateStr: string | null | undefined): string => {
      if (!dateStr) return "";
      const d = new Date(dateStr);
      const now = new Date();
      const diffMin = Math.floor((now.getTime() - d.getTime()) / 60000);
      if (diffMin < 1) return t("time_just_now");
      if (diffMin < 60) return t("time_min_ago", { n: diffMin });
      const diffH = Math.floor(diffMin / 60);
      if (diffH < 24) return t("time_h_ago", { n: diffH });
      const diffD = Math.floor(diffH / 24);
      if (diffD < 7) return t("time_d_ago", { n: diffD });
      return d.toLocaleDateString(locale, { day: "numeric", month: "short" });
    },
    [locale, t]
  );
}

// ──────────────────────────────────────────────
//  Sub-components & Icons
// ──────────────────────────────────────────────

function SealIcon({ className = "" }: { className?: string }) {
  return (
    <svg aria-hidden="true" className={className} viewBox="0 0 40 40" fill="none">
      <circle cx="20" cy="20" r="18" stroke="currentColor" strokeWidth="1.5" opacity="0.3" />
      <circle cx="20" cy="20" r="13" stroke="currentColor" strokeWidth="1" opacity="0.2" />
      <path d="M20 8 L22 12 L26 10 L25 15 L29 16 L25 19 L27 24 L22 22 L20 27 L18 22 L13 24 L15 19 L11 16 L15 15 L14 10 L18 12 Z" fill="currentColor" opacity="0.15" />
      <text x="20" y="22" textAnchor="middle" fill="currentColor" fontSize="8" fontWeight="600" opacity="0.4" fontFamily="serif">CM</text>
    </svg>
  );
}

function CloseIcon({ className = "" }: { className?: string }) {
  return (
    <svg aria-hidden="true" className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
    </svg>
  );
}

function CopyIcon({ className = "" }: { className?: string }) {
  return (
    <svg aria-hidden="true" className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
    </svg>
  );
}

function ResendIcon({ className = "" }: { className?: string }) {
  return (
    <svg aria-hidden="true" className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M16.023 9.348h4.992v-.001M2.985 19.644v-4.992m0 0h4.992m-4.993 0l3.181 3.183a8.25 8.25 0 0013.803-3.7M4.031 9.865a8.25 8.25 0 0113.803-3.7l3.181 3.182" />
    </svg>
  );
}

function ChevronIcon({ className = "" }: { className?: string }) {
  return (
    <svg aria-hidden="true" className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M8.25 4.5l7.5 7.5-7.5 7.5" />
    </svg>
  );
}

function SearchIcon({ className = "" }: { className?: string }) {
  return (
    <svg aria-hidden="true" className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M21 21l-5.197-5.197m0 0A7.5 7.5 0 105.196 5.196a7.5 7.5 0 0010.607 10.607z" />
    </svg>
  );
}

// Reusable Section Header Component
function SectionHeader({ title }: { title: string }) {
  return (
    <div className="flex items-center gap-4 mb-8">
      <h3 className="text-[11px] font-medium text-ink/40 uppercase tracking-[0.2em] whitespace-nowrap">{title}</h3>
      <div className="h-px w-full bg-stone/50 flex-1"></div>
      <div className="w-1 h-1 rounded-full bg-brass"></div>
    </div>
  );
}

// ──────────────────────────────────────────────
//  Searchable Select Component (Adapted for Ledger Style)
// ──────────────────────────────────────────────

function SearchableSelect({
  options,
  value,
  onChange,
  placeholder,
  renderOption,
  emptyMessage = "Aucun résultat",
  variant = "boxed"
}: {
  options: { value: string; label: string; searchText: string; disabled?: boolean }[];
  value: string;
  onChange: (v: string) => void;
  placeholder: string;
  renderOption?: (opt: { value: string; label: string }) => React.ReactNode;
  emptyMessage?: string;
  variant?: "ledger" | "boxed";
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const ref = useRef<HTMLDivElement>(null);

  const filtered = useMemo(
    () =>
      query.trim()
        ? options.filter((o) => o.searchText.toLowerCase().includes(query.toLowerCase()))
        : options,
    [options, query],
  );

  const selectedLabel = options.find((o) => o.value === value)?.label;

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
        setQuery("");
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const triggerClasses = variant === "ledger"
    ? "w-full flex items-center justify-between gap-2 px-0 py-2 text-sm bg-transparent border-0 border-b border-stone/50 rounded-none transition-colors duration-300 hover:border-stone-300 focus:outline-none focus:border-brass focus:ring-0"
    : "w-full flex items-center justify-between gap-2 px-4 py-2.5 text-sm bg-transparent border border-stone/50 rounded-lg transition-colors duration-300 hover:border-stone-300 focus:outline-none focus:border-ink/80 focus:ring-0";

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-haspopup="listbox"
        aria-expanded={open}
        className={triggerClasses}
      >
        <span className={`truncate ${value ? "text-ink" : "text-ink/40"}`}>
          {selectedLabel ?? placeholder}
        </span>
        <svg
          className={`w-4 h-4 text-ink/30 transition-transform duration-300 ${open ? "rotate-180" : ""}`}
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
        >
          <path strokeLinecap="round" strokeLinejoin="round" d="M19.5 8.25l-7.5 7.5-7.5-7.5" />
        </svg>
      </button>

      {open && (
        // Dropdown floats, so it gets the shadow
        <div className="absolute z-50 mt-2 w-full bg-white rounded-lg shadow-xl border border-stone/50 overflow-hidden animate-reveal">
          <div className="p-2 border-b border-stone/50">
            <div className="flex items-center gap-2 px-3 py-1.5 bg-stone/10 rounded-md">
              <SearchIcon className="w-4 h-4 text-ink/30" />
              <input
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Rechercher..."
                className="flex-1 bg-transparent text-sm text-ink placeholder:text-ink/30 outline-none"
              />
            </div>
          </div>
          <div className="max-h-52 overflow-y-auto py-1 scrollbar-thin">
            {filtered.length === 0 ? (
              <p className="px-4 py-3 text-sm text-ink/40 text-center">{emptyMessage}</p>
            ) : (
              filtered.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  disabled={opt.disabled}
                  onClick={() => {
                    onChange(opt.value);
                    setOpen(false);
                    setQuery("");
                  }}
                  className={`w-full text-left px-4 py-2.5 text-sm transition-colors duration-150 ${
                    opt.value === value
                      ? "bg-stone/10 text-ink font-medium"
                      : "text-ink/70 hover:bg-stone/5"
                  } ${opt.disabled ? "opacity-40 cursor-not-allowed" : ""}`}
                >
                  {renderOption ? renderOption(opt) : opt.label}
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}

// ──────────────────────────────────────────────
//  Main Dashboard Component
// ──────────────────────────────────────────────

function DashboardHost() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { setOpen, setActiveView: reportView } = useDashboardSidebar();

  const viewFromUrl = useMemo(() => {
    const raw = searchParams.get("view");
    return VALID_VIEWS.includes(raw as ViewSlug) ? (raw as ViewSlug) : null;
  }, [searchParams]);

  const RESIDENCE_STORAGE_KEY = "checkmein_selected_residence";
  const [selectedResidence, setSelectedResidence] = useState<string | null>(null);
  const [buildings, setBuildings] = useState<{ name: string; apartmentCount: number }[]>([]);
  const [buildingsLoading, setBuildingsLoading] = useState(true);
  const [activeView, setActiveView] = useState<ViewSlug>(viewFromUrl ?? "nouveau-client");
  const [mounted, setMounted] = useState(false);

  const [isScrolled, setIsScrolled] = useState(false);

  const [liveResidenceId, setLiveResidenceId] = useState<string | null>(null);
  const [liveNotification, setLiveNotification] = useState<CheckinCompletedPayload | null>(null);

  const [apartments, setApartments] = useState<Apartment[]>([]);
  const [bookings, setBookings] = useState<BookingListItem[]>([]);
  const [bookingTotal, setBookingTotal] = useState(0);
  const [bookingPage, setBookingPage] = useState(1);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const BOOKINGS_PER_PAGE = 50;

  const [roomId, setRoomId] = useState("");
  const [accessCode, setAccessCode] = useState("");
  const [guestName, setGuestName] = useState("");
  const [guestPhone, setGuestPhone] = useState("+212 ");
  const [guestEmail, setGuestEmail] = useState("");
  const [checkinDate, setCheckinDate] = useState("");
  const [checkoutDate, setCheckoutDate] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [createdBooking, setCreatedBooking] = useState<Booking | null>(null);
  const [deliveryStatus, setDeliveryStatus] = useState<string | null>(null);

  // Timer de réconciliation de l'envoi différé : après la création d'une
  // réservation, l'envoi WhatsApp part en arrière-plan côté backend — on
  // re-charge la liste silencieusement ~2,5 s plus tard pour afficher le
  // statut de livraison réel (whatsapp_sent / email_sent / link_failed).
  const sendReconcileTimer = useRef<number | null>(null);

  const [actionError, setActionError] = useState<string | null>(null);
  const [copiedBookingId, setCopiedBookingId] = useState<string | null>(null);

  const [selectedApartment, setSelectedApartment] = useState<Apartment | null>(null);
  const [showApartmentEdit, setShowApartmentEdit] = useState(false);
  const [savingApartment, setSavingApartment] = useState(false);
  const [apartmentError, setApartmentError] = useState<string | null>(null);

  const [statusFilter, setStatusFilter] = useState<string>("");

  const [occupancyFilter, setOccupancyFilter] = useState<string>("");
  const [occupantQuery, setOccupantQuery] = useState("");
  const [occupantResults, setOccupantResults] = useState<RoomOccupant[] | null>(null);
  const [occupantSearching, setOccupantSearching] = useState(false);

  const [identityView, setIdentityView] = useState<{
    checkinId: string;
    occupantName: string;
    roomNumber: string;
  } | null>(null);
  const [identityUrls, setIdentityUrls] = useState<Record<string, { url: string; expires_in_seconds: number }> | null>(null);
  const [identityLoading, setIdentityLoading] = useState(false);
  const [identityError, setIdentityError] = useState<string | null>(null);

  useEffect(() => {
    setMounted(true);
    return () => {
      if (sendReconcileTimer.current != null) window.clearTimeout(sendReconcileTimer.current);
    };
  }, []);

  useEffect(() => {
    const handleScroll = () => setIsScrolled(window.scrollY > 10);
    window.addEventListener("scroll", handleScroll, { passive: true });
    return () => window.removeEventListener("scroll", handleScroll);
  }, []);

  useEffect(() => {
    setActiveView(viewFromUrl ?? "nouveau-client");
  }, [viewFromUrl]);

  useEffect(() => {
    reportView(activeView);
  }, [activeView, reportView]);

  useEffect(() => {
    api.me().then((u) => {
      // Un super admin n'a aucune résidence rattachée : le dashboard hôte
      // (réservations/appartements) lui est inutilisable et afficherait
      // « Aucun bâtiment trouvé ». On le redirige vers son écran de gestion.
      if (u.role === "super_admin") {
        router.replace("/dashboard/super");
        return;
      }
      setLiveResidenceId(u.residence_id);
    }).catch(() => {});
  }, [router]);

  useEffect(() => {
    api.listApartments().then((rooms) => {
      const buildingMap = new Map<string, number>();
      for (const room of rooms) {
        const name = room.building_name || "Salamanca";
        buildingMap.set(name, (buildingMap.get(name) || 0) + 1);
      }
      setBuildings(Array.from(buildingMap.entries()).map(([name, count]) => ({ name, apartmentCount: count })));
      try {
        const saved = window.localStorage.getItem(RESIDENCE_STORAGE_KEY);
        if (saved && buildingMap.has(saved)) setSelectedResidence(saved);
        else if (saved) window.localStorage.removeItem(RESIDENCE_STORAGE_KEY);
      } catch {}
    }).catch(() => {}).finally(() => setBuildingsLoading(false));
  }, []);

  const load = useCallback((opts?: { quiet?: boolean }) => {
    if (!selectedResidence) return;
    // Mode silencieux : rafraîchit sans faire clignoter le skeleton — utilisé
    // par la réconciliation de l'envoi différé (le contenu reste affiché).
    if (!opts?.quiet) setLoading(true);
    setError(null);
    Promise.all([
      api.listApartments(selectedResidence).catch(() => [] as Apartment[]),
      api.listBookings({ building: selectedResidence, page: 1, per_page: BOOKINGS_PER_PAGE }).catch(() => ({
        items: [] as BookingListItem[], total: 0, page: 1, per_page: BOOKINGS_PER_PAGE, total_pages: 1,
      })),
    ])
      .then(([rooms, res]) => {
        setApartments(rooms);
        setBookings(res.items);
        setBookingTotal(res.total);
        setBookingPage(1);
      })
      .catch(() => setError("Impossible de charger les données"))
      .finally(() => setLoading(false));
  }, [selectedResidence]);

  const loadMore = useCallback(() => {
    if (!selectedResidence || loadingMore) return;
    setLoadingMore(true);
    const nextPage = bookingPage + 1;
    api.listBookings({ building: selectedResidence, page: nextPage, per_page: BOOKINGS_PER_PAGE })
      .then((res) => {
        setBookings((prev) => [...prev, ...res.items]);
        setBookingPage(res.page);
        setBookingTotal(res.total);
      })
      .catch(() => {})
      .finally(() => setLoadingMore(false));
  }, [selectedResidence, bookingPage, loadingMore]);

  useEffect(() => {
    if (selectedResidence) load();
  }, [selectedResidence, load]);

  useReceptionSocket(liveResidenceId, (payload) => {
    load();
    setLiveNotification(payload);
  });

  useEffect(() => {
    if (!liveNotification) return;
    const timer = setTimeout(() => setLiveNotification(null), 8000);
    return () => clearTimeout(timer);
  }, [liveNotification]);

  function resetForm() {
    setRoomId(""); setAccessCode(""); setGuestName(""); setGuestPhone("+212 "); setGuestEmail("");
    setCheckinDate(""); setCheckoutDate(""); setCreateError(null); setCreatedBooking(null); setDeliveryStatus(null);
  }

  function goToView(v: ViewSlug) {
    const params = new URLSearchParams(searchParams.toString());
    if (v === "nouveau-client") params.delete("view");
    else params.set("view", v);
    const qs = params.toString();
    router.replace(qs ? `/dashboard?${qs}` : "/dashboard");
  }

  function handleSwitchResidence() {
    setSelectedResidence(null);
    try { window.localStorage.removeItem(RESIDENCE_STORAGE_KEY); } catch {}
    router.replace("/dashboard");
  }

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, [activeView, selectedResidence]);

  const stayDuration = useMemo(() => {
    if (!checkinDate || !checkoutDate) return null;
    const msPerDay = 24 * 60 * 60 * 1000;
    const start = new Date(checkinDate + "T00:00:00");
    const end = new Date(checkoutDate + "T00:00:00");
    if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return null;
    const diff = Math.round((end.getTime() - start.getTime()) / msPerDay);
    return diff > 0 ? diff : null;
  }, [checkinDate, checkoutDate]);

  async function handleCreateBooking(e: React.FormEvent) {
    e.preventDefault();
    if (!roomId || !accessCode.trim() || !guestName.trim() || !guestPhone.trim()) return;
    setCreating(true);
    setCreateError(null);
    setCreatedBooking(null);
    setDeliveryStatus("Envoi en cours...");

    try {
      const booking = await api.createBooking({
        room_id: roomId,
        access_code: accessCode.trim(),
        guest_name: guestName.trim(),
        guest_phone: guestPhone.trim(),
        // WhatsApp est le canal principal : l'email n'est qu'un repli.
        // S'il est vide on omet le champ (le backend le gère).
        ...(guestEmail.trim() ? { guest_email: guestEmail.trim() } : {}),
        ...(checkinDate ? { checkin_date: checkinDate } : {}),
        ...(checkoutDate ? { checkout_date: checkoutDate } : {}),
        ...(stayDuration ? { stay_duration: stayDuration } : {}),
      });

      setCreatedBooking(booking);
      if (booking.status === "link_failed") {
        setDeliveryStatus("Échec de l'envoi (WhatsApp + email)");
      } else if (!booking.sent_at) {
        // Envoi différé en arrière-plan (backend) : le POST répond avant la
        // fin de l'appel Infobip. On affiche « Envoi en cours » puis on
        // re-charge silencieusement la liste ET on re-sonde cette réservation
        // pour révéler le statut de livraison réel (whatsapp_sent /
        // email_sent / link_failed).
        setDeliveryStatus("Envoi en cours...");
        if (sendReconcileTimer.current != null) window.clearTimeout(sendReconcileTimer.current);
        sendReconcileTimer.current = window.setTimeout(async () => {
          load({ quiet: true });
          try {
            const fresh = await api.getBooking(booking.id);
            if (fresh.status === "link_failed") {
              setDeliveryStatus("Échec de l'envoi (WhatsApp + email)");
            } else {
              const dl = DELIVERY_LABEL[fresh.delivery_status ?? ""];
              setDeliveryStatus(dl ? `Envoyé par ${dl}` : "Lien envoyé");
            }
          } catch {
            // La re-sonde a échoué — on garde « Envoi en cours... »; la liste
            // rafraîchie par load() montre déjà le statut réel.
          }
        }, 2500);
      } else {
        const dl = DELIVERY_LABEL[booking.delivery_status ?? ""];
        setDeliveryStatus(dl ? `Envoyé par ${dl}` : "Lien envoyé");
      }
      load();
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "Erreur lors de la création");
      setDeliveryStatus(null);
    } finally {
      setCreating(false);
    }
  }

  async function handleCopyLink(url: string | null | undefined, bookingId: string) {
    if (!url) return;
    try {
      await navigator.clipboard.writeText(url);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = url;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    }
    setCopiedBookingId(bookingId);
    setTimeout(() => setCopiedBookingId(null), 2000);
  }

  async function handleResend(bookingId: string) {
    setActionError(null);
    try {
      await api.resendBookingLink(bookingId);
      load();
    } catch {
      setActionError("Impossible de renvoyer le lien — vérifiez la configuration WhatsApp/email");
    }
  }

  async function handleCancel(bookingId: string) {
    if (!confirm("Annuler cette réservation ? Le lien sera invalidé.")) return;
    setActionError(null);
    try {
      await api.cancelBooking(bookingId);
      load();
    } catch {
      setActionError("Impossible d'annuler la réservation");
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
      if (selectedApartment.id) {
        const { id, ...rest } = selectedApartment;
        await api.updateApartment(id, rest as ApartmentUpdate);
      } else {
        const s = selectedApartment;
        await api.createApartment({
          room_number: s.room_number, floor: s.floor ?? undefined, address: s.address ?? undefined,
          google_maps_url: s.google_maps_url ?? undefined, parking_info: s.parking_info ?? undefined,
          wifi_name: s.wifi_name ?? undefined, wifi_password: s.wifi_password ?? undefined,
          house_rules: s.house_rules ?? undefined, arrival_instructions: s.arrival_instructions ?? undefined,
          residence_guide: s.residence_guide ?? undefined, useful_contacts: s.useful_contacts ?? undefined,
          checkin_time: s.checkin_time ?? undefined, checkout_time: s.checkout_time ?? undefined,
          building_name: s.building_name ?? undefined,
          requires_identity_scan: s.requires_identity_scan,
          requires_signature: s.requires_signature,
          access_code_reveal_mode: s.access_code_reveal_mode,
        });
      }
      setShowApartmentEdit(false);
      setSelectedApartment(null);
      const rooms = await api.listApartments(selectedResidence ?? undefined).catch(() => [] as Apartment[]);
      setApartments(rooms);
    } catch (err) {
      setApartmentError(err instanceof Error ? err.message : "Erreur lors de la sauvegarde");
    } finally {
      setSavingApartment(false);
    }
  }

  function handleSearchOccupants(q: string) {
    setOccupantQuery(q);
    if (!q.trim()) {
      setOccupantResults(null);
      return;
    }
    setOccupantSearching(true);
    api.searchRooms(q.trim())
      .then((results) => setOccupantResults(results))
      .catch(() => setOccupantResults([]))
      .finally(() => setOccupantSearching(false));
  }

  function handleViewIdentity(r: RoomOccupant) {
    if (!r.checkin_id || !r.occupant) return;
    setIdentityView({
      checkinId: r.checkin_id,
      occupantName: `${r.occupant.first_name ?? ""} ${r.occupant.last_name ?? ""}`.trim() || "Occupant",
      roomNumber: r.room.room_number,
    });
    setIdentityUrls(null);
    setIdentityError(null);
    setIdentityLoading(true);
    api.getIdentityDocumentUrl(r.checkin_id)
      .then(setIdentityUrls)
      .catch(() => setIdentityError("Impossible de charger la carte d'identité — aucun document scanné pour cette réservation."))
      .finally(() => setIdentityLoading(false));
  }

  const residenceApartments = useMemo(() => {
    let filtered = apartments.filter((a) => a.is_active);
    if (occupancyFilter === "libre") filtered = filtered.filter((a) => !a.is_occupied);
    else if (occupancyFilter === "occupe") filtered = filtered.filter((a) => a.is_occupied);
    return filtered;
  }, [apartments, occupancyFilter]);

  const filteredBookings = useMemo(
    () => (statusFilter ? bookings.filter((b) => b.status === statusFilter) : bookings),
    [bookings, statusFilter],
  );

  const apartmentOptions = useMemo(
    () =>
      residenceApartments.map((a) => ({
        value: a.id,
        label: a.is_occupied ? `🟡 App. ${a.room_number} — Occupé` : `🟢 App. ${a.room_number} — Libre`,
        searchText: `${a.building_name ?? ""} ${a.room_number} ${a.floor ?? ""} app${a.room_number}`,
      })),
    [residenceApartments],
  );

  const formatDate = useFormatDate();

  // ──────────────────────────────────────────────
  //  RENDER: Residence Switcher
  // ──────────────────────────────────────────────

  if (!selectedResidence || !mounted) {
    if (!mounted) return null;

    return (
      <div className="min-h-screen flex items-center justify-center p-6 bg-stone/10">
        <button
          onClick={() => setOpen(true)}
          className="lg:hidden fixed top-4 left-4 w-10 h-10 rounded-md flex items-center justify-center text-ink/50 hover:text-ink hover:bg-stone/20 transition-colors duration-300"
          aria-label="Ouvrir le menu"
        >
          <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M3.75 6.75h16.5M3.75 12h16.5m-16.5 5.25h16.5" />
          </svg>
        </button>
        <div className="w-full max-w-xl space-y-12 animate-reveal">
          <div className="text-center space-y-4">
            <SealIcon className="w-12 h-12 mx-auto text-ink/30" />
            <div>
              <h1 className="font-display italic text-4xl text-ink tracking-tight">
                CheckMeIn Résidences
              </h1>
              <p className="text-xs text-ink/40 mt-2 tracking-[0.2em] uppercase">
                Sélectionnez une résidence
              </p>
            </div>
          </div>

          <div className="bg-white border border-stone/50 rounded-lg overflow-hidden">
            {buildingsLoading ? (
              <div className="text-center py-16">
                <div className="w-8 h-8 mx-auto rounded-full border-2 border-stone/30 border-t-brass animate-spin" />
                <p className="text-xs text-ink/40 mt-4 uppercase tracking-wider">Chargement...</p>
              </div>
            ) : buildings.length === 0 ? (
              <div className="text-center py-16">
                <p className="text-sm text-ink/50">Aucun bâtiment trouvé</p>
              </div>
            ) : (
              <ul className="divide-y divide-stone/50">
                {buildings.map((r) => (
                  <li key={r.name}>
                    <button
                      onClick={() => {
                        setSelectedResidence(r.name);
                        try { window.localStorage.setItem(RESIDENCE_STORAGE_KEY, r.name); } catch {}
                      }}
                      className="w-full text-left p-6 hover:bg-stone/5 transition-colors duration-300 flex items-center justify-between group"
                    >
                      <div>
                        <h2 className="font-display italic text-xl text-ink tracking-tight">{r.name}</h2>
                        <p className="text-[11px] text-ink/40 mt-1 uppercase tracking-wider">
                          {r.apartmentCount} Unité{r.apartmentCount > 1 ? "s" : ""}
                        </p>
                      </div>
                      <ChevronIcon className="w-5 h-5 text-ink/30 group-hover:text-brass group-hover:translate-x-1 transition-all duration-300" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>
    );
  }

  // ──────────────────────────────────────────────
  //  RENDER: Scoped Dashboard
  // ──────────────────────────────────────────────

  return (
    <div className="min-h-screen pb-24 bg-stone/10">
      <style>{`
        .scrollbar-thin::-webkit-scrollbar { width: 6px; height: 6px; }
        .scrollbar-thin::-webkit-scrollbar-track { background: transparent; }
        .scrollbar-thin::-webkit-scrollbar-thumb { background-color: rgba(15, 23, 42, 0.1); border-radius: 20px; }
        .scrollbar-thin::-webkit-scrollbar-thumb:hover { background-color: rgba(15, 23, 42, 0.2); }
      `}</style>
      
      <header className={`sticky top-0 z-30 transition-all duration-300 bg-white/80 backdrop-blur-md ${isScrolled ? 'border-stone/50' : 'border-transparent'} border-b`}>
        <div className="max-w-5xl mx-auto px-6 h-16 flex items-center justify-between">
          <button
            onClick={() => setOpen(true)}
            className="lg:hidden w-9 h-9 rounded-md flex items-center justify-center text-ink/40 hover:text-ink hover:bg-stone/10 transition-colors duration-300"
            aria-label="Menu"
          >
            <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M3.75 6.75h16.5M3.75 12h16.5m-16.5 5.25h16.5" />
            </svg>
          </button>

          <span className="font-display italic text-lg text-ink tracking-tight select-none">
            CheckMeIn
          </span>

          <button
            onClick={handleSwitchResidence}
            className="flex items-center gap-1.5 text-xs font-medium text-ink/50 hover:text-ink transition-colors duration-300 px-3 py-2 rounded-md hover:bg-stone/10 border border-transparent hover:border-stone/50"
          >
            <svg aria-hidden="true" className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M15 10.5a3 3 0 11-6 0 3 3 0 016 0z" />
              <path strokeLinecap="round" strokeLinejoin="round" d="M19.5 10.5c0 7.142-7.5 11.25-7.5 11.25S4.5 17.642 4.5 10.5a7.5 7.5 0 1115 0z" />
            </svg>
            {selectedResidence}
          </button>
        </div>
      </header>

      <main className="max-w-3xl mx-auto px-6 py-16 space-y-16">
        {liveNotification && (
          <div className="bg-white border border-stone/50 rounded-lg px-4 py-4 flex items-center gap-4 animate-reveal">
            <div className="w-2 h-2 shrink-0 rounded-full bg-verde animate-pulse"></div>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium text-ink">
                {liveNotification.guest_name ? `Check-in terminé — ${liveNotification.guest_name}` : "Check-in terminé"}
                {liveNotification.room_number ? ` · App. ${liveNotification.room_number}` : ""}
              </p>
              <p className="text-xs text-ink/40 mt-0.5">La liste des réservations a été actualisée.</p>
            </div>
            <button
              onClick={() => setLiveNotification(null)}
              className="w-8 h-8 rounded-md flex items-center justify-center text-ink/30 hover:text-ink hover:bg-stone/10 transition-colors duration-300 shrink-0"
              aria-label="Fermer la notification"
            >
              <CloseIcon className="w-4 h-4" />
            </button>
          </div>
        )}

        {error && !loading && (
          <div className="bg-white border border-stone/50 rounded-lg p-16 text-center animate-reveal">
            <div className="w-2 h-2 mx-auto mb-4 rounded-full bg-clay"></div>
            <p className="text-sm text-ink/60 mb-4">{error}</p>
            <button
              onClick={() => load()}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-md bg-ink text-white text-xs font-medium uppercase tracking-[0.15em] hover:bg-ink-light transition-all duration-300 active:translate-y-px"
            >
              Réessayer
            </button>
          </div>
        )}

        {/* ─── VIEW: Nouveau Client (Ledger Form) ─── */}
        {activeView === "nouveau-client" && !error && (
          <div className="animate-reveal">
            {createdBooking ? (
              <div className="bg-white border border-stone/50 rounded-lg p-12 space-y-10">
                <div className="text-center space-y-4 pb-8 border-b border-stone/50">
                  <div className="w-2 h-2 mx-auto rounded-full bg-verde animate-pulse"></div>
                  <div>
                    <h2 className="font-display italic text-2xl text-ink tracking-tight">
                      Lien envoyé à {guestName}
                    </h2>
                    <p className="text-xs text-ink/40 mt-2 uppercase tracking-[0.15em]">{deliveryStatus}</p>
                  </div>
                </div>

                <div className="bg-stone/5 border border-stone/50 rounded-md p-4 flex items-center gap-3">
                  <div className={`w-2 h-2 rounded-full ${createdBooking.status === "link_failed" ? "bg-clay" : "bg-verde"}`} />
                  <div className="text-sm">
                    <span className="font-medium text-ink/70">
                      {createdBooking.status === "link_failed" ? "Échec de la livraison" : "Livré avec succès"}
                    </span>
                    <p className="text-xs text-ink/40 mt-0.5">
                      {createdBooking.status === "link_failed"
                        ? "WhatsApp et email ont échoué — copiez le lien ci-dessus ou réessayez."
                        : `Le lien a été envoyé à ${guestName}${guestEmail ? ` (${DELIVERY_LABEL[createdBooking.delivery_status ?? ""] ?? "WhatsApp"})` : " par WhatsApp"}`}
                    </p>
                  </div>
                </div>

                {createdBooking.booking_url && (
                  <div className="space-y-2">
                    <p className="text-[11px] font-medium text-ink/40 uppercase tracking-[0.15em]">Lien d'accès sécurisé</p>
                    <div className="flex items-center gap-2">
                      <input
                        readOnly
                        value={createdBooking.booking_url}
                        className="flex-1 px-4 py-2.5 text-sm font-mono bg-transparent border border-stone/50 rounded-md text-ink/70 truncate focus:outline-none"
                      />
                      <button
                        onClick={() => handleCopyLink(createdBooking.booking_url!, createdBooking.id)}
                        className="shrink-0 px-4 py-2.5 rounded-md border border-stone/50 text-xs font-medium uppercase tracking-[0.15em] text-ink/60 hover:bg-stone/10 hover:text-ink transition-all duration-300 flex items-center gap-1.5 active:translate-y-px"
                      >
                        <CopyIcon className="w-4 h-4" />
                        {copiedBookingId === createdBooking.id ? "Copié" : "Copier"}
                      </button>
                    </div>
                  </div>
                )}

                <div className="flex items-center gap-3 pt-4">
                  <button
                    onClick={resetForm}
                    className="flex-1 px-5 py-3 rounded-md bg-ink text-white text-xs font-medium uppercase tracking-[0.15em] hover:bg-ink-light transition-all duration-300 active:translate-y-px"
                  >
                    Nouvelle réservation
                  </button>
                  {createdBooking.status === "link_failed" && (
                    <button
                      onClick={async () => {
                        await api.resendBookingLink(createdBooking.id);
                        setDeliveryStatus("Lien renvoyé");
                        load();
                      }}
                      className="px-5 py-3 rounded-md border border-stone/50 text-xs font-medium uppercase tracking-[0.15em] text-ink/60 hover:bg-stone/10 transition-all duration-300 active:translate-y-px"
                    >
                      Réessayer l'envoi
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <form onSubmit={handleCreateBooking} className="bg-white border border-stone/50 rounded-lg overflow-hidden">
                <div className="p-12 border-b border-stone/50">
                  <h2 className="font-display italic text-3xl text-ink tracking-tight">
                    Nouveau client
                  </h2>
                  <p className="text-xs text-ink/40 mt-2 uppercase tracking-[0.15em]">
                    Enregistrez l'arrivée
                  </p>
                </div>

                <div className="p-12 space-y-16">
                  {/* Section: Client Details */}
                  <div className="space-y-6">
                    <SectionHeader title="Détails du client" />
                    
                    <div className="space-y-8">
                      <label className="block">
                        <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Nom du client *</span>
                        <input
                          value={guestName}
                          onChange={(e) => setGuestName(e.target.value)}
                          placeholder="Prénom et nom"
                          required
                          className="mt-1 w-full px-0 py-2 text-sm bg-transparent border-0 border-b border-stone/50 rounded-none transition-colors duration-300 focus:outline-none focus:border-brass focus:ring-0 placeholder:text-ink/20"
                        />
                      </label>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-8">
                        <label className="block">
                          <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Téléphone *</span>
                          <input
                            type="tel"
                            value={guestPhone}
                            onChange={(e) => setGuestPhone(e.target.value)}
                            placeholder="+212 6XX XX XX XX"
                            required
                            className="mt-1 w-full px-0 py-2 text-sm bg-transparent border-0 border-b border-stone/50 rounded-none transition-colors duration-300 focus:outline-none focus:border-brass focus:ring-0 placeholder:text-ink/20"
                          />
                        </label>
                        <label className="block">
                          <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Email (repli)</span>
                          <input
                            type="email"
                            value={guestEmail}
                            onChange={(e) => setGuestEmail(e.target.value)}
                            placeholder="client@exemple.com (optionnel — WhatsApp en principal)"
                            className="mt-1 w-full px-0 py-2 text-sm bg-transparent border-0 border-b border-stone/50 rounded-none transition-colors duration-300 focus:outline-none focus:border-brass focus:ring-0 placeholder:text-ink/20"
                          />
                        </label>
                      </div>
                    </div>
                  </div>

                  {/* Section: Stay & Access */}
                  <div className="space-y-6">
                    <SectionHeader title="Séjour & Accès" />
                    
                    <label className="block">
                      <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Appartement *</span>
                      <div className="mt-1">
                        <SearchableSelect
                          options={apartmentOptions}
                          value={roomId}
                          onChange={setRoomId}
                          placeholder="Sélectionner un appartement..."
                          emptyMessage={loading ? "Chargement..." : "Aucun appartement disponible"}
                          variant="ledger"
                        />
                      </div>
                    </label>

                    <label className="block">
                      <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Code d'accès *</span>
                      <input
                        value={accessCode}
                        onChange={(e) => setAccessCode(e.target.value)}
                        placeholder="Code généré dans TTLock"
                        required
                        className="mt-1 w-full px-0 py-2 text-sm bg-transparent border-0 border-b border-stone/50 rounded-none transition-colors duration-300 focus:outline-none focus:border-brass focus:ring-0 placeholder:text-ink/20 font-mono tracking-wider"
                      />
                    </label>

                    <div>
                      <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Durée du séjour</span>
                      <div className="mt-1 grid grid-cols-2 gap-8">
                        <label className="block">
                          <span className="text-[10px] text-ink/40 uppercase tracking-wider">Arrivée</span>
                          <input
                            type="date"
                            value={checkinDate}
                            onChange={(e) => setCheckinDate(e.target.value)}
                            className="mt-1 w-full px-0 py-2 text-sm bg-transparent border-0 border-b border-stone/50 rounded-none transition-colors duration-300 focus:outline-none focus:border-brass focus:ring-0"
                          />
                        </label>
                        <label className="block">
                          <span className="text-[10px] text-ink/40 uppercase tracking-wider">Départ</span>
                          <input
                            type="date"
                            value={checkoutDate}
                            onChange={(e) => setCheckoutDate(e.target.value)}
                            min={checkinDate || undefined}
                            className="mt-1 w-full px-0 py-2 text-sm bg-transparent border-0 border-b border-stone/50 rounded-none transition-colors duration-300 focus:outline-none focus:border-brass focus:ring-0"
                          />
                        </label>
                      </div>
                      <p className="text-xs text-ink/40 mt-3">
                        {stayDuration ? `${stayDuration} nuit${stayDuration > 1 ? "s" : ""} — rappel envoyé la veille du départ` : "Optionnel — permet l'envoi d'un rappel la veille du départ"}
                      </p>
                    </div>
                  </div>

                  {createError && (
                    <div className="flex items-center gap-2.5 bg-clay-mist/10 border border-clay/20 rounded-md px-4 py-3 text-sm text-clay-dark">
                      <svg aria-hidden="true" className="w-4 h-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                        <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
                      </svg>
                      {createError}
                    </div>
                  )}
                </div>

                <div className="px-12 py-8 bg-stone/5 border-t border-stone/50 flex justify-end">
                  <button
                    type="submit"
                    disabled={creating || !roomId || !accessCode.trim() || !guestName.trim() || !guestPhone.trim()}
                    className="w-full sm:w-auto px-10 py-3.5 rounded-md bg-ink text-white text-xs font-medium uppercase tracking-[0.2em] transition-all duration-300 disabled:opacity-30 disabled:cursor-not-allowed hover:bg-ink-light active:scale-[0.99] active:translate-y-px"
                  >
                    {creating ? (
                      <span className="flex items-center justify-center gap-2">
                        <svg aria-hidden="true" className="w-4 h-4 animate-spin" fill="none" viewBox="0 0 24 24">
                          <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                          <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
                        </svg>
                        Envoi...
                      </span>
                    ) : (
                      "Envoyer le lien"
                    )}
                  </button>
                </div>
              </form>
            )}
          </div>
        )}

        {/* ─── VIEW: Réservations ─── */}
        {activeView === "reservations" && !error && (
          <div className="animate-reveal space-y-10">
            <div className="flex items-center justify-between border-b border-stone/50 pb-4">
              <div>
                <h2 className="font-display italic text-3xl text-ink tracking-tight">Réservations</h2>
                <p className="text-xs text-ink/40 mt-1 uppercase tracking-wider">
                  {bookings.length} Total{bookingTotal > bookings.length ? ` sur ${bookingTotal}` : ""}
                </p>
              </div>
              <button
                onClick={() => load()}
                className="w-9 h-9 rounded-md border border-stone/50 flex items-center justify-center text-ink/40 hover:text-ink hover:border-ink/30 hover:bg-stone/10 transition-colors duration-300 active:translate-y-px"
                aria-label="Actualiser"
              >
                <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M16.023 9.348h4.992v-.001M2.985 19.644v-4.992m0 0h4.992m-4.993 0l3.181 3.183a8.25 8.25 0 0013.803-3.7M4.031 9.865a8.25 8.25 0 0113.803-3.7l3.181 3.182" />
                </svg>
              </button>
            </div>

            <div className="flex items-center gap-2 overflow-x-auto pb-2 scrollbar-none">
              {[
                { value: "", label: "Toutes" },
                { value: "link_sent", label: "Envoyé" },
                { value: "link_failed", label: "Échec" },
                { value: "completed", label: "Terminé" },
                { value: "identity_verified", label: "ID vérifiée" },
                { value: "cancelled", label: "Annulé" },
              ].map((f) => (
                <button
                  key={f.value}
                  onClick={() => setStatusFilter(statusFilter === f.value ? "" : f.value)}
                  aria-pressed={statusFilter === f.value}
                  className={`shrink-0 px-4 py-1.5 text-[11px] font-medium uppercase tracking-[0.15em] rounded-none transition-all duration-300 ${
                    statusFilter === f.value
                      ? "bg-brass text-white border border-brass"
                      : "bg-transparent text-ink/50 border border-stone/50 hover:border-ink/30 hover:text-ink"
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>

            {actionError && (
              <div className="flex items-center gap-2.5 bg-clay-mist/10 border border-clay/20 rounded-md px-4 py-3 text-sm text-clay-dark">
                <svg aria-hidden="true" className="w-4 h-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
                </svg>
                <span className="flex-1">{actionError}</span>
                <button onClick={() => setActionError(null)} className="text-xs underline underline-offset-2">Ignorer</button>
              </div>
            )}

            {loading && <ListSkeleton rows={4} />}

            {!loading && filteredBookings.length === 0 && (
              <div className="bg-white border border-stone/50 rounded-lg p-16 text-center">
                <p className="text-sm font-medium text-ink/70">
                  {statusFilter ? "Aucune réservation avec ce statut" : "Aucune réservation"}
                </p>
                <p className="text-xs text-ink/40 mt-1">
                  {statusFilter ? "Essayez un autre filtre." : "Créez votre première réservation."}
                </p>
                <button
                  onClick={() => { goToView("nouveau-client"); setStatusFilter(""); }}
                  className="mt-5 px-5 py-2.5 rounded-md bg-ink text-white text-xs font-medium uppercase tracking-[0.15em] hover:bg-ink-light transition-all duration-300 active:translate-y-px"
                >
                  Nouveau client
                </button>
              </div>
            )}

            {!loading && filteredBookings.length > 0 && (
              <div className="bg-white border border-stone/50 rounded-lg overflow-hidden">
                <ul className="divide-y divide-stone/50">
                  {filteredBookings.map((b, idx) => {
                    const badge = STATUS_BADGE[b.status] || STATUS_BADGE.pending;
                    const isCancellable = b.status === "pending" || b.status === "link_sent" || b.status === "link_failed" || b.status === "link_opened";
                    const guestDisplay = [b.guest_first_name, b.guest_last_name].filter(Boolean).join(" ") || null;

                    return (
                      <li
                        key={b.id}
                        onClick={() => router.push(`/dashboard/reservations/${b.id}`)}
                        role="button"
                        tabIndex={0}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            router.push(`/dashboard/reservations/${b.id}`);
                          }
                        }}
                        className="relative p-6 animate-rise transition-colors duration-300 hover:bg-stone/[0.03] cursor-pointer group"
                        style={{ animationDelay: `${idx * 30}ms` }}
                      >
                        {/* Hover accent line */}
                        <span className="absolute left-0 top-0 bottom-0 w-px bg-brass scale-y-0 group-hover:scale-y-100 transition-transform duration-300 origin-top" />
                        
                        <div className="flex items-start gap-4">
                          <div className="w-10 h-10 rounded-full border border-stone/50 flex items-center justify-center font-display text-sm text-ink/60 shrink-0 mt-0.5">
                            {guestDisplay ? guestDisplay.split(" ").map((n) => n[0]).join("").slice(0, 2).toUpperCase() : "?"}
                          </div>

                          <div className="flex-1 min-w-0">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-medium text-base text-ink truncate">
                                {guestDisplay || b.guest_phone}
                              </span>
                              <div className="flex items-center gap-1.5">
                                <span className={`w-1.5 h-1.5 rounded-full ${badge.dotColor} ${badge.pulse ? 'animate-pulse' : ''}`}></span>
                                <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">{badge.label}</span>
                              </div>
                            </div>

                            <div className="flex items-center gap-4 mt-2 text-xs text-ink/40">
                              <span className="font-mono font-medium text-ink/50 border border-stone/50 rounded px-1.5 py-0.5">
                                App. {b.room_number}
                              </span>
                              <span className="flex items-center gap-1.5">
                                <svg aria-hidden="true" className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                                  <path strokeLinecap="round" strokeLinejoin="round" d="M10.5 1.5H8.25A2.25 2.25 0 006 3.75v16.5a2.25 2.25 0 002.25 2.25h7.5A2.25 2.25 0 0018 20.25V3.75a2.25 2.25 0 00-2.25-2.25H13.5m-3 0V3h3V1.5m-3 0h3m-3 18.75h3" />
                                </svg>
                                {b.guest_phone}
                              </span>
                              <span className="hidden sm:inline">{formatDate(b.created_at)}</span>
                            </div>

                            <div className="flex items-center gap-2 mt-3 flex-wrap">
                              {b.identity_verified && (
                                <span className="text-[10px] font-medium text-ink/40 border border-stone/50 rounded px-1.5 py-0.5">
                                  ✓ ID vérifiée
                                </span>
                              )}
                              {b.signed && (
                                <span className="text-[10px] font-medium text-ink/40 border border-stone/50 rounded px-1.5 py-0.5">
                                  ✓ Signé
                                </span>
                              )}
                              {b.delivery_status && (
                                <span className="text-[10px] font-medium text-ink/40 border border-stone/50 rounded px-1.5 py-0.5 flex items-center gap-1">
                                  <svg aria-hidden="true" className="w-2.5 h-2.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                                    <path strokeLinecap="round" strokeLinejoin="round" d="M21.75 6.75v10.5a2.25 2.25 0 01-2.25 2.25h-15a2.25 2.25 0 01-2.25-2.25V6.75m19.5 0A2.25 2.25 0 0019.5 4.5h-15a2.25 2.25 0 00-2.25 2.25m19.5 0v.243a2.25 2.25 0 01-1.07 1.916l-7.5 4.615a2.25 2.25 0 01-2.36 0L3.32 8.91a2.25 2.25 0 01-1.07-1.916V6.75" />
                                  </svg>
                                  {DELIVERY_LABEL[b.delivery_status] || b.delivery_status}
                                </span>
                              )}
                            </div>
                          </div>

                          {isCancellable && (
                            <div
                              className="flex items-center gap-1 shrink-0 ml-2"
                              onClick={(e) => e.stopPropagation()}
                              onKeyDown={(e) => e.stopPropagation()}
                            >
                              <button
                                onClick={() => handleCopyLink(b.booking_url, b.id)}
                                className="w-8 h-8 rounded-md flex items-center justify-center text-ink/30 hover:text-ink hover:bg-stone/10 transition-colors duration-300"
                                title="Copier le lien"
                                aria-label="Copier le lien"
                              >
                                {copiedBookingId === b.id ? (
                                  <svg aria-hidden="true" className="w-4 h-4 text-verde" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                                    <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                                  </svg>
                                ) : (
                                  <CopyIcon className="w-4 h-4" />
                                )}
                              </button>
                              <button
                                onClick={() => handleResend(b.id)}
                                className="w-8 h-8 rounded-md flex items-center justify-center text-ink/30 hover:text-ink hover:bg-stone/10 transition-colors duration-300"
                                title="Renvoyer"
                                aria-label="Renvoyer"
                              >
                                <ResendIcon className="w-4 h-4" />
                              </button>
                              <button
                                onClick={() => handleCancel(b.id)}
                                className="w-8 h-8 rounded-md flex items-center justify-center text-ink/30 hover:text-clay hover:bg-clay-mist/10 transition-colors duration-300"
                                title="Annuler"
                                aria-label="Annuler"
                              >
                                <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                                  <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                                </svg>
                              </button>
                            </div>
                          )}

                          <div className="flex items-center shrink-0 ml-1 text-ink/20 group-hover:text-brass group-hover:translate-x-0.5 transition-all duration-300">
                            <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                              <path strokeLinecap="round" strokeLinejoin="round" d="M8.25 4.5l7.5 7.5-7.5 7.5" />
                            </svg>
                          </div>
                        </div>
                      </li>
                    );
                  })}
                </ul>
                
                {bookingTotal > bookings.length && (
                  <div className="p-4 border-t border-stone/50 bg-stone/5 flex justify-center">
                    <button
                      onClick={loadMore}
                      disabled={loadingMore}
                      className="inline-flex items-center gap-2 px-6 py-2.5 rounded-md border border-stone/50 bg-transparent text-xs font-medium uppercase tracking-[0.15em] text-ink/60 hover:border-brass hover:text-ink hover:bg-white transition-all duration-300 disabled:opacity-50 active:translate-y-px"
                    >
                      {loadingMore ? (
                        <>
                          <svg aria-hidden="true" className="w-4 h-4 animate-spin" fill="none" viewBox="0 0 24 24">
                            <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                            <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
                          </svg>
                          Chargement...
                        </>
                      ) : (
                        <>
                          Charger plus
                          <span className="text-[10px] text-ink/40">
                            ({bookingTotal - bookings.length} restantes)
                          </span>
                        </>
                      )}
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* ─── VIEW: Appartements ─── */}
        {activeView === "appartements" && !error && (
          <div className="animate-reveal space-y-10">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-stone/50 pb-4">
              <div>
                <h2 className="font-display italic text-3xl text-ink tracking-tight">Appartements</h2>
                <p className="text-xs text-ink/40 mt-1 uppercase tracking-wider">
                  {residenceApartments.length}/{apartments.length} Unité{apartments.length !== 1 ? "s" : ""} · {selectedResidence}
                </p>
              </div>
              <div className="flex items-center gap-2">
                {[
                  { value: "", label: "Tous" },
                  { value: "libre", label: "Libre" },
                  { value: "occupe", label: "Occupé" },
                ].map((f) => (
                  <button
                    key={f.value}
                    onClick={() => setOccupancyFilter(f.value)}
                    aria-pressed={occupancyFilter === f.value}
                    className={`px-3.5 py-1.5 text-[11px] font-medium uppercase tracking-[0.15em] transition-all duration-300 ${
                      occupancyFilter === f.value
                        ? "bg-brass text-white border border-brass"
                        : "bg-transparent text-ink/50 border border-stone/50 hover:border-ink/30 hover:text-ink"
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="relative">
              <div className="flex items-center gap-2 px-4 py-3 bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus-within:border-ink/80 focus-within:ring-0">
                <SearchIcon className="w-4 h-4 text-ink/30 shrink-0" />
                <input
                  value={occupantQuery}
                  onChange={(e) => handleSearchOccupants(e.target.value)}
                  placeholder="Rechercher un occupant (appartement, nom ou téléphone)..."
                  className="flex-1 text-sm text-ink placeholder:text-ink/20 bg-transparent outline-none"
                />
                {occupantSearching && (
                  <div className="w-4 h-4 border-2 border-stone/30 border-t-brass rounded-full animate-spin" />
                )}
                {occupantQuery && !occupantSearching && (
                  <button
                    onClick={() => { setOccupantQuery(""); setOccupantResults(null); }}
                    className="text-ink/30 hover:text-ink transition-colors duration-300"
                    aria-label="Effacer la recherche"
                  >
                    <CloseIcon className="w-4 h-4" />
                  </button>
                )}
              </div>
              {occupantResults !== null && occupantQuery.trim() && (
                <div className="absolute z-20 mt-2 w-full bg-white border border-stone/50 rounded-lg shadow-xl overflow-hidden animate-reveal max-h-60 overflow-y-auto scrollbar-thin">
                  {occupantResults.length === 0 ? (
                    <p className="px-4 py-3 text-sm text-ink/40 text-center">Aucun occupant trouvé</p>
                  ) : (
                    occupantResults.map((r) => (
                      <div key={r.checkin_id ?? r.room.room_number} className="px-4 py-3 border-b border-stone/50 last:border-b-0 hover:bg-stone/5 transition-colors duration-300">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-mono font-medium text-ink/40">App. {r.room.room_number}</span>
                          {r.occupant ? (
                             <div className="flex items-center gap-1.5">
                               <span className={`w-1.5 h-1.5 rounded-full ${r.checkin_status === "completed" ? "bg-verde" : "bg-brass animate-pulse"}`}></span>
                               <span className="text-[10px] font-medium text-ink/50 uppercase tracking-wider">
                                 {r.checkin_status === "completed" ? "Terminé" : "Actif"}
                               </span>
                             </div>
                          ) : (
                             <div className="flex items-center gap-1.5">
                               <span className="w-1.5 h-1.5 rounded-full bg-verde"></span>
                               <span className="text-[10px] font-medium text-ink/50 uppercase tracking-wider">Libre</span>
                             </div>
                          )}
                        </div>
                        {r.occupant && (
                          <div className="mt-1.5">
                            <p className="text-sm text-ink/80 font-medium">
                              {r.occupant.first_name ?? ""} {r.occupant.last_name ?? ""}
                              {r.occupant.phone && <span className="text-ink/40 font-normal ml-2">{r.occupant.phone}</span>}
                            </p>
                            {(r.occupant.nationality || r.occupant.date_of_birth) && (
                              <p className="text-xs text-ink/40 mt-0.5">
                                {[r.occupant.nationality, r.occupant.date_of_birth].filter(Boolean).join(" · ")}
                              </p>
                            )}
                            {r.arrival_time && (
                              <p className="text-xs text-ink/30 mt-0.5">Arrivée le {formatDate(r.arrival_time)}</p>
                            )}
                            <div className="flex items-center gap-1.5 mt-2 flex-wrap">
                              {r.identity_verified ? (
                                <span className="text-[10px] font-medium text-ink/40 border border-stone/50 rounded px-1.5 py-0.5">Identité vérifiée</span>
                              ) : (
                                <span className="text-[10px] font-medium text-ink/40 border border-stone/50 rounded px-1.5 py-0.5">Identité non vérifiée</span>
                              )}
                              {r.identity_mismatch && (
                                <span className="text-[10px] font-medium text-clay-dark border border-clay/30 bg-clay-mist/10 rounded px-1.5 py-0.5">Écart détecté</span>
                              )}
                              {r.signed && (
                                <span className="text-[10px] font-medium text-ink/40 border border-stone/50 rounded px-1.5 py-0.5">Règlement signé</span>
                              )}
                              {r.checkin_id && (
                                <button
                                  onClick={() => handleViewIdentity(r)}
                                  className="text-[10px] font-medium text-white bg-ink rounded px-2 py-0.5 hover:bg-ink-light transition-colors duration-300 flex items-center gap-1 active:translate-y-px"
                                >
                                  <svg aria-hidden="true" className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                                    <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 8.25h19.5M2.25 9h19.5m-16.5 5.25h6m-6 2.25h3m-3.75 3h15a2.25 2.25 0 002.25-2.25V6.75A2.25 2.25 0 0019.5 4.5h-15a2.25 2.25 0 00-2.25 2.25v10.5A2.25 2.25 0 004.5 19.5z" />
                                  </svg>
                                  Carte d'identité
                                </button>
                              )}
                            </div>
                          </div>
                        )}
                      </div>
                    ))
                  )}
                </div>
              )}
            </div>

            <div className="flex justify-end">
              <button
                onClick={() => {
                  setSelectedApartment({
                    id: "", room_number: "", floor: null, is_active: true, is_occupied: false,
                    address: null, google_maps_url: null, parking_info: null, wifi_name: null, wifi_password: null,
                    house_rules: null, arrival_instructions: null, residence_guide: null, useful_contacts: null,
                    checkin_time: null, checkout_time: null, building_name: selectedResidence,
                    requires_identity_scan: true, requires_signature: true, access_code_reveal_mode: "after_identity",
                  });
                  setShowApartmentEdit(true);
                  setApartmentError(null);
                }}
                className="px-4 py-2.5 rounded-md bg-ink text-white text-[11px] font-medium uppercase tracking-[0.15em] hover:bg-ink-light transition-all duration-300 flex items-center gap-1.5 active:translate-y-px"
              >
                <svg aria-hidden="true" className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M12 4.5v15m7.5-7.5h-15" />
                </svg>
                Ajouter
              </button>
            </div>

            {loading ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {[1, 2, 3, 4, 5, 6].map((i) => (
                  <div key={i} className="bg-white border border-stone/50 rounded-lg p-6 space-y-3">
                    <Skeleton className="h-4 w-24 rounded" />
                    <Skeleton className="h-3 w-full rounded" />
                    <Skeleton className="h-3 w-2/3 rounded" />
                  </div>
                ))}
              </div>
            ) : residenceApartments.length === 0 ? (
              <div className="bg-white border border-stone/50 rounded-lg p-16 text-center">
                <p className="text-sm text-ink/50">Aucun appartement dans cette résidence</p>
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {residenceApartments.map((apt) => (
                  <div
                    key={apt.id}
                    className="bg-white border border-stone/50 rounded-lg p-6 transition-colors duration-300 hover:border-ink/30 animate-rise flex flex-col"
                  >
                    <div className="flex items-start justify-between mb-4 pb-4 border-b border-stone/50">
                      <div>
                        <span className="text-3xl font-display italic text-ink tracking-tight">
                          {apt.room_number}
                        </span>
                        <div className="flex items-center gap-1.5 mt-1">
                          <span className={`w-1.5 h-1.5 rounded-full ${apt.is_occupied ? "bg-clay" : "bg-verde"}`}></span>
                          <span className="text-[10px] font-medium text-ink/50 uppercase tracking-wider">
                            {apt.is_occupied ? "Occupé" : "Libre"}
                          </span>
                        </div>
                      </div>
                      <button
                        onClick={() => handleEditApartment(apt)}
                        className="text-xs font-medium text-ink/40 hover:text-ink transition-colors duration-300 p-1 rounded-md hover:bg-stone/10"
                      >
                        <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                          <path strokeLinecap="round" strokeLinejoin="round" d="M16.862 4.487l1.687-1.688a1.875 1.875 0 112.652 2.652L10.582 16.07a4.5 4.5 0 01-1.897 1.13L6 18l.8-2.685a4.5 4.5 0 011.13-1.897l8.932-8.931zm0 0L19.5 7.125" />
                        </svg>
                      </button>
                    </div>

                    <div className="space-y-2 text-xs text-ink/50 flex-1">
                      {apt.address && (
                        <p className="flex items-center gap-1.5 truncate">
                          <svg aria-hidden="true" className="w-3 h-3 shrink-0 text-ink/30" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                            <path strokeLinecap="round" strokeLinejoin="round" d="M15 10.5a3 3 0 11-6 0 3 3 0 016 0z" />
                            <path strokeLinecap="round" strokeLinejoin="round" d="M19.5 10.5c0 7.142-7.5 11.25-7.5 11.25S4.5 17.642 4.5 10.5a7.5 7.5 0 1115 0z" />
                          </svg>
                          {apt.address}
                        </p>
                      )}
                      <div className="flex items-center gap-3 text-ink/40">
                        {apt.checkin_time && <span>In: {apt.checkin_time}</span>}
                        {apt.checkout_time && <span>Out: {apt.checkout_time}</span>}
                      </div>
                      {apt.wifi_name && (
                        <p className="flex items-center gap-1.5 truncate">
                          <svg aria-hidden="true" className="w-3 h-3 shrink-0 text-ink/30" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                            <path strokeLinecap="round" strokeLinejoin="round" d="M8.288 15.038a5.25 5.25 0 017.424 0M5.106 11.856c3.807-3.808 9.98-3.808 13.788 0M1.924 8.674c5.565-5.565 14.587-5.565 20.152 0M12.53 18.22l-.53.53-.53-.53a.75.75 0 011.06 0z" />
                          </svg>
                          {apt.wifi_name}
                        </p>
                      )}
                    </div>

                    <div className="flex items-center gap-1.5 mt-4 pt-4 border-t border-stone/50 flex-wrap">
                      {apt.parking_info && (
                        <span className="text-[10px] font-medium text-ink/40 border border-stone/50 rounded px-1.5 py-0.5">Parking</span>
                      )}
                      {apt.requires_identity_scan && (
                        <span className="text-[10px] font-medium text-ink/40 border border-stone/50 rounded px-1.5 py-0.5">Scan ID</span>
                      )}
                      {apt.requires_signature && (
                        <span className="text-[10px] font-medium text-ink/40 border border-stone/50 rounded px-1.5 py-0.5">Signature</span>
                      )}
                      {apt.access_code_reveal_mode === "immediate" && (
                        <span className="text-[10px] font-medium text-ink/40 border border-stone/50 rounded px-1.5 py-0.5">Code visible</span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {showApartmentEdit && selectedApartment && (
              <div className="fixed inset-0 z-50 flex items-start justify-center pt-12 pb-12 overflow-y-auto bg-ink/30 backdrop-blur-sm animate-reveal">
                <div className="bg-white rounded-lg shadow-xl border border-stone/50 w-full max-w-2xl mx-4 overflow-y-auto max-h-[calc(100vh-6rem)] scrollbar-thin">
                  <form onSubmit={handleSaveApartment} className="p-12 space-y-12">
                    <div className="flex items-center justify-between border-b border-stone/50 pb-4">
                      <h3 className="font-display italic text-2xl text-ink tracking-tight">
                        {selectedApartment.id ? `Appartement ${selectedApartment.room_number}` : "Nouvel appartement"}
                      </h3>
                      <button
                        type="button"
                        onClick={() => setShowApartmentEdit(false)}
                        className="w-9 h-9 rounded-md flex items-center justify-center text-ink/40 hover:text-ink hover:bg-stone/10 transition-colors duration-300"
                        aria-label="Fermer"
                      >
                        <CloseIcon className="w-5 h-5" />
                      </button>
                    </div>

                    {/* Identification */}
                    <div className="space-y-4">
                      <SectionHeader title="Identification" />
                      <div className="grid grid-cols-3 gap-4">
                        <label className="block">
                          <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Résidence</span>
                          <select
                            value={selectedApartment.building_name ?? ""}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, building_name: e.target.value || null })}
                            className="mt-1 w-full px-3 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0"
                          >
                            <option value="">—</option>
                            {buildings.map((b) => (
                              <option key={b.name} value={b.name}>{b.name}</option>
                            ))}
                          </select>
                        </label>
                        <label className="block">
                          <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Appartement</span>
                          <input
                            value={selectedApartment.room_number}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, room_number: e.target.value })}
                            placeholder="A101"
                            className="mt-1 w-full px-3 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0 placeholder:text-ink/20"
                          />
                        </label>
                        <label className="block">
                          <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Étage</span>
                          <input
                            value={selectedApartment.floor ?? ""}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, floor: e.target.value || null })}
                            className="mt-1 w-full px-3 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0"
                          />
                        </label>
                      </div>
                    </div>

                    {/* Access */}
                    <div className="space-y-4">
                      <SectionHeader title="Accès" />
                      <div className="grid grid-cols-2 gap-4">
                        <label className="block">
                          <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Arrivée</span>
                          <input
                            value={selectedApartment.checkin_time ?? ""}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, checkin_time: e.target.value || null })}
                            placeholder="15:00"
                            className="mt-1 w-full px-3 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0 placeholder:text-ink/20"
                          />
                        </label>
                        <label className="block">
                          <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Départ</span>
                          <input
                            value={selectedApartment.checkout_time ?? ""}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, checkout_time: e.target.value || null })}
                            placeholder="11:00"
                            className="mt-1 w-full px-3 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0 placeholder:text-ink/20"
                          />
                        </label>
                      </div>
                    </div>

                    {/* Location */}
                    <div className="space-y-4">
                      <SectionHeader title="Localisation" />
                      <label className="block">
                        <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Adresse</span>
                        <input
                          value={selectedApartment.address ?? ""}
                          onChange={(e) => setSelectedApartment({ ...selectedApartment, address: e.target.value || null })}
                          className="mt-1 w-full px-3 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0"
                        />
                      </label>
                      <label className="block">
                        <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Google Maps</span>
                        <input
                          value={selectedApartment.google_maps_url ?? ""}
                          onChange={(e) => setSelectedApartment({ ...selectedApartment, google_maps_url: e.target.value || null })}
                          placeholder="https://maps.google.com/..."
                          className="mt-1 w-full px-3 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0 placeholder:text-ink/20"
                        />
                      </label>
                      <label className="block">
                        <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Parking</span>
                        <input
                          value={selectedApartment.parking_info ?? ""}
                          onChange={(e) => setSelectedApartment({ ...selectedApartment, parking_info: e.target.value || null })}
                          placeholder="Place n°12, parking souterrain"
                          className="mt-1 w-full px-3 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0 placeholder:text-ink/20"
                        />
                      </label>
                    </div>

                    {/* WiFi */}
                    <div className="space-y-4">
                      <SectionHeader title="WiFi" />
                      <div className="grid grid-cols-2 gap-4">
                        <label className="block">
                          <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Réseau</span>
                          <input
                            value={selectedApartment.wifi_name ?? ""}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, wifi_name: e.target.value || null })}
                            className="mt-1 w-full px-3 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0"
                          />
                        </label>
                        <label className="block">
                          <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Mot de passe</span>
                          <input
                            value={selectedApartment.wifi_password ?? ""}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, wifi_password: e.target.value || null })}
                            className="mt-1 w-full px-3 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0"
                          />
                        </label>
                      </div>
                    </div>

                    {/* Contacts & Rules */}
                    <div className="space-y-4">
                      <SectionHeader title="Contacts & Règles" />
                      <label className="block">
                        <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Contacts utiles</span>
                        <textarea
                          value={selectedApartment.useful_contacts ?? ""}
                          onChange={(e) => setSelectedApartment({ ...selectedApartment, useful_contacts: e.target.value || null })}
                          rows={3}
                          placeholder={'ex. Gardien : Ahmed, +212 6XX XX XX XX\nMénage : Nadia, +212 6XX XX XX XX'}
                          className="mt-1 w-full px-3 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0 resize-none placeholder:text-ink/20"
                        />
                      </label>
                      <label className="block">
                        <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Règlement intérieur</span>
                        <textarea
                          value={selectedApartment.house_rules ?? ""}
                          onChange={(e) => setSelectedApartment({ ...selectedApartment, house_rules: e.target.value || null })}
                          rows={2}
                          className="mt-1 w-full px-3 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0 resize-none"
                        />
                      </label>
                      <label className="block">
                        <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Instructions d'arrivée</span>
                        <textarea
                          value={selectedApartment.arrival_instructions ?? ""}
                          onChange={(e) => setSelectedApartment({ ...selectedApartment, arrival_instructions: e.target.value || null })}
                          rows={2}
                          className="mt-1 w-full px-3 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0 resize-none"
                        />
                      </label>
                      <label className="block">
                        <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">Guide de la résidence</span>
                        <textarea
                          value={selectedApartment.residence_guide ?? ""}
                          onChange={(e) => setSelectedApartment({ ...selectedApartment, residence_guide: e.target.value || null })}
                          rows={2}
                          className="mt-1 w-full px-3 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0 resize-none"
                        />
                      </label>
                    </div>

                    {/* Options */}
                    <div className="space-y-4">
                      <SectionHeader title="Options" />
                      <div className="flex flex-wrap items-center gap-6">
                        <label className="flex items-center gap-2 text-sm cursor-pointer">
                          <input
                            type="checkbox"
                            checked={selectedApartment.requires_identity_scan}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, requires_identity_scan: e.target.checked })}
                            className="rounded border-stone/50 text-brass focus:ring-brass/20"
                          />
                          <span className="text-ink/70">Scan d'identité obligatoire</span>
                        </label>
                        <label className="flex items-center gap-2 text-sm cursor-pointer">
                          <input
                            type="checkbox"
                            checked={selectedApartment.requires_signature}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, requires_signature: e.target.checked })}
                            className="rounded border-stone/50 text-brass focus:ring-brass/20"
                          />
                          <span className="text-ink/70">Signature obligatoire</span>
                        </label>
                      </div>
                    </div>

                    {apartmentError && (
                      <div className="flex items-center gap-2.5 bg-clay-mist/10 border border-clay/20 rounded-md px-4 py-3 text-sm text-clay-dark">
                        <svg aria-hidden="true" className="w-4 h-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                          <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
                        </svg>
                        {apartmentError}
                      </div>
                    )}

                    <div className="flex items-center justify-end gap-3 pt-4 border-t border-stone/50">
                      <button
                        type="button"
                        onClick={() => setShowApartmentEdit(false)}
                        className="px-5 py-2.5 rounded-md border border-stone/50 text-xs font-medium uppercase tracking-[0.15em] text-ink/50 hover:text-ink hover:bg-stone/10 transition-colors duration-300 active:translate-y-px"
                      >
                        Annuler
                      </button>
                      <button
                        type="submit"
                        disabled={savingApartment}
                        className="px-6 py-2.5 rounded-md bg-ink text-white text-xs font-medium uppercase tracking-[0.15em] hover:bg-ink-light transition-colors duration-300 disabled:opacity-40 active:translate-y-px"
                      >
                        {savingApartment ? "Sauvegarde..." : "Enregistrer"}
                      </button>
                    </div>
                  </form>
                </div>
              </div>
            )}
          </div>
        )}

      </main>

      {identityView && (
        <div
          className="fixed inset-0 z-50 flex items-start justify-center pt-12 pb-12 overflow-y-auto bg-ink/30 backdrop-blur-sm animate-reveal"
          onClick={() => setIdentityView(null)}
        >
          <div
            className="bg-white rounded-lg shadow-xl border border-stone/50 w-full max-w-lg mx-4 overflow-y-auto max-h-[calc(100vh-6rem)] scrollbar-thin"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="p-12">
              <div className="flex items-center justify-between border-b border-stone/50 pb-4">
                <div>
                  <h3 className="font-display italic text-2xl text-ink tracking-tight">Carte d'identité</h3>
                  <p className="text-xs text-ink/40 mt-1 uppercase tracking-wider">
                    {identityView.occupantName} — App. {identityView.roomNumber}
                  </p>
                </div>
                <button
                  onClick={() => setIdentityView(null)}
                  className="w-9 h-9 rounded-md flex items-center justify-center text-ink/40 hover:text-ink hover:bg-stone/10 transition-colors duration-300"
                  aria-label="Fermer"
                >
                  <CloseIcon className="w-5 h-5" />
                </button>
              </div>

              <div className="mt-8 space-y-6">
                {identityLoading && (
                  <div className="flex items-center justify-center gap-2 py-16 text-sm text-ink/50">
                    <div className="w-5 h-5 border-2 border-stone/30 border-t-brass rounded-full animate-spin" />
                    Chargement de la pièce d'identité…
                  </div>
                )}
                {identityError && !identityLoading && (
                  <p className="text-sm text-clay-dark py-4 text-center">{identityError}</p>
                )}
                {identityUrls && !identityLoading && (
                  <div className="space-y-6">
                    {Object.entries(identityUrls).map(([side, info]) => (
                      <div key={side}>
                        <p className="text-[11px] font-semibold text-ink/40 uppercase tracking-wider mb-2">
                          {side === "front" ? "Recto" : side === "back" ? "Verso" : "Document"}
                        </p>
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={info.url}
                          alt={`Pièce d'identité — ${side}`}
                          className="w-full rounded-md border border-stone/50 bg-stone/5"
                        />
                      </div>
                    ))}
                    <p className="text-xs text-ink/30 pt-2">
                      Lien sécurisé temporaire (valable 1 heure). La photo n'est pas enregistrée par le navigateur.
                    </p>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function DashboardPage() {
  return (
    <Suspense fallback={null}>
      <DashboardHost />
    </Suspense>
  );
}