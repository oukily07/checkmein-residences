"use client";

import { useEffect, useState, useCallback, useRef, useMemo } from "react";
import { useRouter } from "next/navigation";
import { api, Apartment, ApartmentUpdate, Booking, BookingListItem, ResidenceSettings, RoomOccupant } from "@/lib/api";
import { Badge, Skeleton, ListSkeleton } from "@/components/ui";
import { useI18n } from "@/lib/i18n/I18nProvider";
import { useReceptionSocket, CheckinCompletedPayload } from "@/lib/receptionSocket";

// ──────────────────────────────────────────────
//  Types & Constants
// ──────────────────────────────────────────────

type ViewSlug = "nouveau-client" | "reservations" | "appartements" | "parametres";

interface NavEntry {
  slug: ViewSlug;
  label: string;
  icon: React.ReactNode;
}

const NAV_ITEMS: NavEntry[] = [
  {
    slug: "nouveau-client",
    label: "Nouveau client",
    icon: (
      <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
        <path strokeLinecap="round" strokeLinejoin="round" d="M12 4.5v15m7.5-7.5h-15" />
      </svg>
    ),
  },
  {
    slug: "reservations",
    label: "Réservations",
    icon: (
      <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
        <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
  },
  {
    slug: "appartements",
    label: "Appartements",
    icon: (
      <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
        <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 21h19.5m-18-18v18m10.5-18v18m6-13.5V21M6.75 6.75h.75m-.75 3h.75m-.75 3h.75m3-6h.75m-.75 3h.75m-.75 3h.75M6.75 21v-3.375c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21" />
      </svg>
    ),
  },
  {
    slug: "parametres",
    label: "Paramètres",
    icon: (
      <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
        <path strokeLinecap="round" strokeLinejoin="round" d="M9.594 3.94c.09-.542.56-.94 1.11-.94h2.593c.55 0 1.02.398 1.11.94l.213 1.281c.063.374.313.686.645.87.074.04.147.083.22.127.324.196.72.257 1.075.124l1.217-.456a1.125 1.125 0 011.37.49l1.296 2.247a1.125 1.125 0 01-.26 1.431l-1.003.827c-.293.24-.438.613-.431.992a6.759 6.759 0 010 .255c-.007.378.138.75.43.99l1.005.828c.424.35.534.954.26 1.43l-1.298 2.247a1.125 1.125 0 01-1.369.491l-1.217-.456c-.355-.133-.75-.072-1.076.124a6.57 6.57 0 01-.22.128c-.331.183-.581.495-.644.869l-.213 1.28c-.09.543-.56.941-1.11.941h-2.594c-.55 0-1.02-.398-1.11-.94l-.213-1.281c-.062-.374-.312-.686-.644-.87a6.52 6.52 0 01-.22-.127c-.325-.196-.72-.257-1.076-.124l-1.217.456a1.125 1.125 0 01-1.369-.49l-1.297-2.247a1.125 1.125 0 01.26-1.431l1.004-.827c.292-.24.437-.613.43-.992a6.932 6.932 0 010-.255c.007-.378-.138-.75-.43-.99l-1.004-.828a1.125 1.125 0 01-.26-1.43l1.297-2.247a1.125 1.125 0 011.37-.491l1.216.456c.356.133.751.072 1.076-.124.072-.044.146-.087.22-.128.332-.183.582-.495.644-.869l.214-1.281z" />
        <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
      </svg>
    ),
  },
];

const STATUS_BADGE: Record<string, { variant: "success" | "warning" | "error" | "info"; label: string }> = {
  pending: { variant: "warning", label: "En attente" },
  link_sent: { variant: "info", label: "Lien envoyé" },
  link_failed: { variant: "error", label: "Échec envoi" },
  link_opened: { variant: "info", label: "Lien ouvert" },
  identity_verified: { variant: "info", label: "Identité vérifiée" },
  signed: { variant: "info", label: "Signé" },
  completed: { variant: "success", label: "Terminé" },
  expired: { variant: "error", label: "Expiré" },
  cancelled: { variant: "error", label: "Annulé" },
};

const DELIVERY_LABEL: Record<string, string> = {
  email_sent: "Email",
  email_resent: "Email (renvoyé)",
  email_failed: "Échec email",
  sent: "WhatsApp",
  resent: "WhatsApp (renvoyé)",
  failed: "Échec d'envoi",
};

/**
 * Formatage relatif des dates, localisé via le locale i18n de l'application
 * (les chaînes relatives vivent dans les dicts de traduction).
 */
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
//  Sub-components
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
    <svg aria-hidden="true" className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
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

// ──────────────────────────────────────────────
//  Searchable Select Component
// ──────────────────────────────────────────────

function SearchableSelect({
  options,
  value,
  onChange,
  placeholder,
  renderOption,
  emptyMessage = "Aucun résultat",
}: {
  options: { value: string; label: string; searchText: string; disabled?: boolean }[];
  value: string;
  onChange: (v: string) => void;
  placeholder: string;
  renderOption?: (opt: { value: string; label: string }) => React.ReactNode;
  emptyMessage?: string;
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

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-haspopup="listbox"
        aria-expanded={open}
        className="w-full flex items-center justify-between gap-2 px-4 py-2.5 text-sm bg-white border border-stone/80 rounded-full transition-all hover:border-ink/20 focus:outline-none focus:ring-2 focus:ring-ink/10"
      >
        <span className={`truncate ${value ? "text-ink" : "text-ink/40"}`}>
          {selectedLabel ?? placeholder}
        </span>
        <svg
          className={`w-4 h-4 text-ink/30 transition-transform ${open ? "rotate-180" : ""}`}
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
        >
          <path strokeLinecap="round" strokeLinejoin="round" d="M19.5 8.25l-7.5 7.5-7.5-7.5" />
        </svg>
      </button>

      {open && (
        <div className="absolute z-50 mt-1.5 w-full bg-white border border-stone/80 rounded-2xl shadow-elevated overflow-hidden animate-reveal">
          <div className="p-2 border-b border-stone/60">
            <div className="flex items-center gap-2 px-3 py-1.5 bg-stone rounded-full">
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
          <div className="max-h-52 overflow-y-auto py-1">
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
                  className={`w-full text-left px-4 py-2.5 text-sm transition-colors ${
                    opt.value === value
                      ? "bg-ink/5 text-ink font-medium"
                      : "text-ink/70 hover:bg-stone"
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

export default function DashboardHost() {
  const router = useRouter();

  // ── Residence selection ──
  const [selectedResidence, setSelectedResidence] = useState<string | null>(null);
  const [buildings, setBuildings] = useState<{ name: string; apartmentCount: number }[]>([]);
  const [buildingsLoading, setBuildingsLoading] = useState(true);
  const [activeView, setActiveView] = useState<ViewSlug>("nouveau-client");
  const [sideDrawerOpen, setSideDrawerOpen] = useState(false);
  const [mounted, setMounted] = useState(false);

  // ── Live notifications (WebSocket réception) ──
  const [liveResidenceId, setLiveResidenceId] = useState<string | null>(null);
  const [liveNotification, setLiveNotification] = useState<CheckinCompletedPayload | null>(null);

  // ── Data ──
  const [apartments, setApartments] = useState<Apartment[]>([]);
  const [bookings, setBookings] = useState<BookingListItem[]>([]);
  const [bookingTotal, setBookingTotal] = useState(0);
  const [bookingPage, setBookingPage] = useState(1);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const BOOKINGS_PER_PAGE = 50;

  // ── Booking creation form ──
  const [roomId, setRoomId] = useState("");
  const [accessCode, setAccessCode] = useState("");
  const [guestName, setGuestName] = useState("");
  const [guestPhone, setGuestPhone] = useState("+212 ");
  const [guestEmail, setGuestEmail] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [createdBooking, setCreatedBooking] = useState<Booking | null>(null);
  const [deliveryStatus, setDeliveryStatus] = useState<string | null>(null);

  // ── Booking actions ──
  const [actionError, setActionError] = useState<string | null>(null);
  const [copiedBookingId, setCopiedBookingId] = useState<string | null>(null);

  // ── Apartment edit ──
  const [selectedApartment, setSelectedApartment] = useState<Apartment | null>(null);
  const [showApartmentEdit, setShowApartmentEdit] = useState(false);
  const [savingApartment, setSavingApartment] = useState(false);
  const [apartmentError, setApartmentError] = useState<string | null>(null);

  // ── Settings ──
  const [settings, setSettings] = useState<ResidenceSettings | null>(null);
  const [settingsLoading, setSettingsLoading] = useState(false);

  // ── Booking status filter ──
  const [statusFilter, setStatusFilter] = useState<string>("");

  // ── Apartment filters ──
  const [occupancyFilter, setOccupancyFilter] = useState<string>("");
  const [occupantQuery, setOccupantQuery] = useState("");
  const [occupantResults, setOccupantResults] = useState<RoomOccupant[] | null>(null);
  const [occupantSearching, setOccupantSearching] = useState(false);

  // ── Mount effect ──
  useEffect(() => {
    setMounted(true);
  }, []);

  // ── UUID de la résidence du staff connecté (pour le WebSocket réception) ──
  useEffect(() => {
    api
      .me()
      .then((u) => setLiveResidenceId(u.residence_id))
      .catch(() => {});
  }, []);

  // ── Load building list from API (replace hardcoded RESIDENCES) ──
  useEffect(() => {
    api.listApartments().then((rooms) => {
      const buildingMap = new Map<string, number>();
      for (const room of rooms) {
        const name = room.building_name || "Salamanca";
        buildingMap.set(name, (buildingMap.get(name) || 0) + 1);
      }
      setBuildings(
        Array.from(buildingMap.entries()).map(([name, count]) => ({
          name,
          apartmentCount: count,
        }))
      );
    }).catch(() => {
      // Fallback: keep buildings empty; welcome screen shows an appropriate message
    }).finally(() => setBuildingsLoading(false));
  }, []);

  // ── Load data ──
  const load = useCallback(() => {
    if (!selectedResidence) return;
    setLoading(true);
    setError(null);
    Promise.all([
      api.listApartments(selectedResidence).catch(() => [] as Apartment[]),
      api.listBookings({ building: selectedResidence, page: 1, per_page: BOOKINGS_PER_PAGE }).catch(() => ({
        items: [] as BookingListItem[],
        total: 0,
        page: 1,
        per_page: BOOKINGS_PER_PAGE,
        total_pages: 1,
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

  // ── Pagination : charger la page suivante de réservations ──
  const loadMore = useCallback(() => {
    if (!selectedResidence || loadingMore) return;
    setLoadingMore(true);
    const nextPage = bookingPage + 1;
    api
      .listBookings({ building: selectedResidence, page: nextPage, per_page: BOOKINGS_PER_PAGE })
      .then((res) => {
        setBookings((prev) => [...prev, ...res.items]);
        setBookingPage(res.page);
        setBookingTotal(res.total);
      })
      .catch(() => {
        /* silencieux — bouton "Charger plus" réessayable */
      })
      .finally(() => setLoadingMore(false));
  }, [selectedResidence, bookingPage, loadingMore]);

  useEffect(() => {
    if (selectedResidence) load();
  }, [selectedResidence, load]);

  // ── Réception temps réel : à chaque check-in terminé, rafraîchir les
  // données et afficher une bannière (auto-masquée après 8 s) ──
  useReceptionSocket(liveResidenceId, (payload) => {
    load();
    setLiveNotification(payload);
  });

  useEffect(() => {
    if (!liveNotification) return;
    const timer = setTimeout(() => setLiveNotification(null), 8000);
    return () => clearTimeout(timer);
  }, [liveNotification]);

  // ── Reset form ──
  function resetForm() {
    setRoomId("");
    setAccessCode("");
    setGuestName("");
    setGuestPhone("+212 ");
    setGuestEmail("");
    setCreateError(null);
    setCreatedBooking(null);
    setDeliveryStatus(null);
  }

  // ── Change residence ──
  function handleSwitchResidence() {
    setSelectedResidence(null);
    setActiveView("nouveau-client");
    setSideDrawerOpen(false);
  }

  // ── Scroll to top on view change ──
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, [activeView, selectedResidence]);

  // ── Create booking ──
  async function handleCreateBooking(e: React.FormEvent) {
    e.preventDefault();
    if (!roomId || !accessCode.trim() || !guestName.trim() || !guestEmail.trim() || !guestPhone.trim()) return;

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
        guest_email: guestEmail.trim(),
      });

      setCreatedBooking(booking);

      if (booking.status === "link_failed") {
        setDeliveryStatus("Échec de l'envoi par email");
      } else {
        setDeliveryStatus("Envoyé par email");
      }

      load();
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "Erreur lors de la création");
      setDeliveryStatus(null);
    } finally {
      setCreating(false);
    }
  }

  // ── Copy link ──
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

  // ── Resend link ──
  async function handleResend(bookingId: string) {
    setActionError(null);
    try {
      await api.resendBookingLink(bookingId);
      load();
    } catch {
      setActionError("Impossible de renvoyer le lien — vérifiez la configuration email");
    }
  }

  // ── Cancel booking ──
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

  // ── Apartment handlers ──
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
        // Update existing apartment
        const { id, ...rest } = selectedApartment;
        await api.updateApartment(id, rest as ApartmentUpdate);
      } else {
        // Create new apartment
        const s = selectedApartment;
        await api.createApartment({
          room_number: s.room_number,
          floor: s.floor ?? undefined,
          address: s.address ?? undefined,
          google_maps_url: s.google_maps_url ?? undefined,
          parking_info: s.parking_info ?? undefined,
          wifi_name: s.wifi_name ?? undefined,
          wifi_password: s.wifi_password ?? undefined,
          house_rules: s.house_rules ?? undefined,
          arrival_instructions: s.arrival_instructions ?? undefined,
          residence_guide: s.residence_guide ?? undefined,
          useful_contacts: s.useful_contacts ?? undefined,
          checkin_time: s.checkin_time ?? undefined,
          checkout_time: s.checkout_time ?? undefined,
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

  // ── Occupant search ──
  function handleSearchOccupants(q: string) {
    setOccupantQuery(q);
    if (!q.trim()) {
      setOccupantResults(null);
      return;
    }
    setOccupantSearching(true);
    api
      .searchRooms(q.trim())
      .then((results) => setOccupantResults(results))
      .catch(() => setOccupantResults([]))
      .finally(() => setOccupantSearching(false));
  }

  // ── Settings handlers ──
  function handleLoadSettings() {
    setSettingsLoading(true);
    api
      .getMyResidence()
      .then((data) => setSettings(data))
      .catch(() => {})
      .finally(() => setSettingsLoading(false));
  }

  // Load settings when parametres view is opened
  useEffect(() => {
    if (activeView === "parametres" && !settings && !settingsLoading) {
      handleLoadSettings();
    }
  }, [activeView]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Filtered apartments ──
  const residenceApartments = useMemo(() => {
    let filtered = apartments.filter((a) => a.is_active);
    if (occupancyFilter === "libre") {
      filtered = filtered.filter((a) => !a.is_occupied);
    } else if (occupancyFilter === "occupe") {
      filtered = filtered.filter((a) => a.is_occupied);
    }
    return filtered;
  }, [apartments, occupancyFilter]);

  // ── Filtered bookings ──
  const filteredBookings = useMemo(
    () =>
      statusFilter ? bookings.filter((b) => b.status === statusFilter) : bookings,
    [bookings, statusFilter],
  );

  // ── Stats ──
  const stats = useMemo(() => {
    const active = bookings.filter((b) => b.status !== "expired" && b.status !== "cancelled" && b.status !== "completed").length;
    const completed = bookings.filter((b) => b.status === "completed").length;
    const identityVerified = bookings.filter((b) => b.identity_verified).length;
    const today = bookings.filter((b) => {
      if (!b.created_at) return false;
      return new Date(b.created_at).toDateString() === new Date().toDateString();
    }).length;
    return { active, completed, identityVerified, today };
  }, [bookings]);

  // ── Apartment options for picker ──
  const apartmentOptions = useMemo(
    () =>
      residenceApartments.map((a) => ({
        value: a.id,
        label: a.is_occupied
          ? `🟡 App. ${a.room_number} — Occupé`
          : `🟢 App. ${a.room_number} — Libre`,
        searchText: `${a.building_name ?? ""} ${a.room_number} ${a.floor ?? ""} app${a.room_number}`,
      })),
    [residenceApartments],
  );

  const formatDate = useFormatDate();

  // ──────────────────────────────────────────────
  //  RENDER: Residence Switcher
  // ──────────────────────────────────────────────

  if (!selectedResidence || !mounted) {
    if (!mounted) {
      return null;
    }

    return (
      <div className="min-h-screen flex items-center justify-center p-6" style={{ backgroundColor: "#F7F4EE" }}>
        <div className="w-full max-w-lg space-y-8 animate-reveal">
          {/* Brand */}
          <div className="text-center space-y-3">
            <SealIcon className="w-14 h-14 mx-auto text-ink/15" />
            <div>
              <h1 className="font-display italic text-3xl text-ink tracking-tight">
                CheckMeIn Résidences
              </h1>
              <p className="text-sm text-ink/40 mt-1.5">
                Sélectionnez une résidence pour commencer
              </p>
            </div>
          </div>

          {/* Residence cards — chargées depuis l'API */}
          <div className="space-y-3">
            {buildingsLoading ? (
              <div className="text-center py-8">
                <div className="w-8 h-8 mx-auto rounded-full border-2 border-brass/30 border-t-brass animate-spin" />
                <p className="text-xs text-ink/40 mt-3">Chargement des bâtiments...</p>
              </div>
            ) : buildings.length === 0 ? (
              <div className="text-center py-8">
                <p className="text-sm text-ink/40">Aucun bâtiment trouvé</p>
              </div>
            ) : (
              buildings.map((r) => (
                <button
                  key={r.name}
                  onClick={() => setSelectedResidence(r.name)}
                  className="w-full text-left bg-white rounded-2xl p-6 border border-stone/70 shadow-sm hover:shadow-md transition-all duration-300 group"
                >
                  <div className="flex items-center justify-between">
                    <div>
                      <h2 className="font-display italic text-xl text-ink tracking-tight group-hover:text-ink/80 transition-colors">
                        {r.name}
                      </h2>
                      <p className="text-sm text-ink/40 mt-1">
                        {r.apartmentCount} appartement{r.apartmentCount > 1 ? "s" : ""}
                      </p>
                    </div>
                    <div className="w-10 h-10 rounded-full bg-ink/5 flex items-center justify-center group-hover:bg-ink/10 transition-colors">
                      <ChevronIcon className="w-5 h-5 text-ink/30 group-hover:text-ink/50 transition-colors" />
                    </div>
                  </div>
                </button>
              ))
            )}
          </div>

          <p className="text-center text-xs text-ink/25">
            Résidences Salamanca · Marrakech
          </p>
        </div>
      </div>
    );
  }

  // ──────────────────────────────────────────────
  //  RENDER: Scoped Dashboard
  // ──────────────────────────────────────────────

  return (
    <div className="min-h-screen" style={{ backgroundColor: "#F7F4EE" }}>
      {/* ── Top Nav ── */}
      <header className="sticky top-0 z-30 bg-white/80 backdrop-blur-xl border-b border-stone/60">
        <div className="max-w-5xl mx-auto px-4 h-14 flex items-center justify-between">
          {/* Hamburger */}
          <button
            onClick={() => setSideDrawerOpen(true)}
            className="w-9 h-9 rounded-full flex items-center justify-center text-ink/40 hover:text-ink hover:bg-stone/60 transition-all"
            aria-label="Menu"
          >
            <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M3.75 6.75h16.5M3.75 12h16.5m-16.5 5.25h16.5" />
            </svg>
          </button>

          {/* Wordmark */}
          <span className="font-display italic text-base text-ink tracking-wide select-none">
            CheckMeIn Résidences
          </span>

          {/* Residence indicator */}
          <button
            onClick={handleSwitchResidence}
            className="flex items-center gap-1.5 text-xs font-medium text-ink/50 hover:text-ink transition-colors px-3 py-1.5 rounded-full hover:bg-stone/60"
          >
            <svg aria-hidden="true" className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M15 10.5a3 3 0 11-6 0 3 3 0 016 0z" />
              <path strokeLinecap="round" strokeLinejoin="round" d="M19.5 10.5c0 7.142-7.5 11.25-7.5 11.25S4.5 17.642 4.5 10.5a7.5 7.5 0 1115 0z" />
            </svg>
            {selectedResidence}
          </button>
        </div>
      </header>

      {/* ── Side Drawer ── */}
      {sideDrawerOpen && (
        <div
          className="fixed inset-0 z-40 bg-ink/20 backdrop-blur-sm animate-fade-in"
          onClick={() => setSideDrawerOpen(false)}
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 w-72 bg-white shadow-elevated transform transition-transform duration-300 ease-out ${
          sideDrawerOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex flex-col h-full">
          {/* Drawer header */}
          <div className="flex items-center justify-between px-5 h-14 border-b border-stone/60">
            <span className="font-display italic text-base text-ink tracking-wide">
              CheckMeIn
            </span>
            <button
              onClick={() => setSideDrawerOpen(false)}
              className="w-8 h-8 rounded-full flex items-center justify-center text-ink/30 hover:text-ink hover:bg-stone/60 transition-all"
              aria-label="Fermer le menu"
            >
              <CloseIcon className="w-4 h-4" />
            </button>
          </div>

          {/* Residence badge */}
          <div className="px-4 pt-4 pb-2">
            <button
              onClick={handleSwitchResidence}
              className="w-full flex items-center gap-2 px-3 py-2 rounded-full bg-stone/70 text-sm text-ink/60 hover:text-ink transition-colors"
            >
              <svg aria-hidden="true" className="w-4 h-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M15 10.5a3 3 0 11-6 0 3 3 0 016 0z" />
                <path strokeLinecap="round" strokeLinejoin="round" d="M19.5 10.5c0 7.142-7.5 11.25-7.5 11.25S4.5 17.642 4.5 10.5a7.5 7.5 0 1115 0z" />
              </svg>
              <span className="truncate">{selectedResidence}</span>
              <svg aria-hidden="true" className="w-3.5 h-3.5 ml-auto text-ink/30" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 15l3-3 3 3m0 0l3-3-3-3m-6 6l-3-3 3-3" />
              </svg>
            </button>
          </div>

          {/* Nav links */}
          <nav className="flex-1 px-3 py-2 space-y-0.5 overflow-y-auto">
            {NAV_ITEMS.map((item) => (
              <button
                key={item.slug}
                onClick={() => {
                  setActiveView(item.slug);
                  setSideDrawerOpen(false);
                }}
                className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-full text-sm font-medium transition-all ${
                  activeView === item.slug
                    ? "bg-ink text-white"
                    : "text-ink/50 hover:text-ink hover:bg-stone/60"
                }`}
              >
                <span className={activeView === item.slug ? "text-white/70" : "text-ink/30"}>
                  {item.icon}
                </span>
                {item.label}
              </button>
            ))}
          </nav>

          {/* Drawer footer */}
          <div className="p-3 border-t border-stone/60">
            <button
              onClick={handleSwitchResidence}
              className="w-full flex items-center gap-3 px-3 py-2.5 rounded-full text-sm text-ink/40 hover:text-ink hover:bg-stone/60 transition-all"
            >
              <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 15L3 9m0 0l6-6M3 9h12a6 6 0 010 12h-3" />
              </svg>
              Changer de résidence
            </button>
          </div>
        </div>
      </aside>

      {/* ── Main Content ── */}
      <main className="max-w-3xl mx-auto px-4 py-6 md:py-8 space-y-6">
        {/* ── Notification live : check-in terminé ── */}
        {liveNotification && (
          <div className="bg-verde/10 border border-verde/30 rounded-2xl px-4 py-3 flex items-center gap-3 animate-reveal">
            <div className="w-9 h-9 shrink-0">
              <svg aria-hidden="true" className="w-9 h-9 text-verde" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium text-ink">
                {liveNotification.guest_name ? `Check-in terminé — ${liveNotification.guest_name}` : "Check-in terminé"}
                {liveNotification.room_number ? ` · App. ${liveNotification.room_number}` : ""}
              </p>
              <p className="text-xs text-ink/40">La liste des réservations a été actualisée.</p>
            </div>
            <button
              onClick={() => setLiveNotification(null)}
              className="w-8 h-8 rounded-full flex items-center justify-center text-ink/30 hover:text-ink hover:bg-white/50 transition-all shrink-0"
              aria-label="Fermer la notification"
            >
              <CloseIcon className="w-4 h-4" />
            </button>
          </div>
        )}

        {error && !loading && (
          <div className="bg-white rounded-2xl shadow-sm border border-stone/70 p-8 text-center animate-reveal">
            <div className="seal-icon w-12 h-12 mx-auto mb-3 text-clay/40">
              <svg aria-hidden="true" className="w-full h-full" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
              </svg>
            </div>
            <p className="text-sm text-ink/60">{error}</p>
            <button
              onClick={load}
              className="mt-4 inline-flex items-center gap-2 px-5 py-2 rounded-full bg-ink text-white text-sm font-medium hover:bg-ink-light transition-all"
            >
              Réessayer
            </button>
          </div>
        )}

        {/* ─── VIEW: Nouveau Client ─── */}
        {activeView === "nouveau-client" && !error && (
          <div className="animate-reveal">
            {createdBooking ? (
              /* ── Success State ── */
              <div className="bg-white rounded-2xl shadow-sm border border-stone/70 p-6 md:p-8 space-y-6">
                <div className="text-center space-y-3">
                  <div className="w-16 h-16 rounded-full bg-verde/10 flex items-center justify-center mx-auto">
                    <svg aria-hidden="true" className="w-8 h-8 text-verde" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                    </svg>
                  </div>
                  <h2 className="font-display italic text-xl text-ink tracking-tight">
                    Lien envoyé à {guestName}
                  </h2>
                  <p className="text-sm text-ink/40">{deliveryStatus}</p>
                </div>

                {/* Delivery status indicator */}
                <div className="bg-stone/50 rounded-2xl p-4 flex items-center gap-3">
                  <div className={`w-2.5 h-2.5 rounded-full ${
                    createdBooking.status === "link_failed" ? "bg-clay" : "bg-verde"
                  }`} />
                  <div className="text-sm">
                    <span className="font-medium text-ink/70">
                      {createdBooking.status === "link_failed"
                        ? "Échec de la livraison"
                        : "Livré avec succès"}
                    </span>
                    <p className="text-xs text-ink/40 mt-0.5">
                      {createdBooking.status === "link_failed"
                        ? `L'email n'a pas pu être délivré à ${guestEmail}. Vous pouvez copier le lien manuellement.`
                        : `Le lien a été envoyé par email à ${guestEmail}`}
                    </p>
                  </div>
                </div>

                {/* Link with copy button */}
                {createdBooking.booking_url && (
                  <div className="space-y-2">
                    <p className="text-xs font-medium text-ink/50 uppercase tracking-wider">Lien d'accès</p>
                    <div className="flex items-center gap-2">
                      <input
                        readOnly
                        value={createdBooking.booking_url}
                        className="flex-1 px-4 py-2.5 text-sm font-mono bg-stone/50 border border-stone/60 rounded-full text-ink/70 truncate"
                      />
                      <button
                        onClick={() => handleCopyLink(createdBooking.booking_url!, createdBooking.id)}
                        className="shrink-0 px-4 py-2.5 rounded-full border border-stone/80 text-sm font-medium text-ink/60 hover:bg-stone/60 hover:text-ink transition-all flex items-center gap-1.5"
                      >
                        <CopyIcon className="w-4 h-4" />
                        {copiedBookingId === createdBooking.id ? "Copié" : "Copier"}
                      </button>
                    </div>
                  </div>
                )}

                {/* Actions */}
                <div className="flex items-center gap-3 pt-2">
                  <button
                    onClick={resetForm}
                    className="flex-1 px-5 py-2.5 rounded-full bg-ink text-white text-sm font-medium hover:bg-ink-light transition-all"
                  >
                    Nouvelle réservation
                  </button>
                  {createdBooking.status === "link_failed" && (
                    <button
                      onClick={async () => {
                        await api.resendBookingLink(createdBooking.id);
                        setDeliveryStatus("Email renvoyé");
                        load();
                      }}
                      className="px-5 py-2.5 rounded-full border border-stone/80 text-sm font-medium text-ink/60 hover:bg-stone/60 transition-all"
                    >
                      Renvoyer l'email
                    </button>
                  )}
                </div>
              </div>
            ) : (
              /* ── Booking Form ── */
              <form onSubmit={handleCreateBooking} className="bg-white rounded-2xl shadow-sm border border-stone/70 p-6 md:p-8 space-y-5">
                {/* Title */}
                <div className="space-y-1">
                  <h2 className="font-display italic text-2xl text-ink tracking-tight">
                    Nouveau client
                  </h2>
                  <p className="text-sm text-ink/40">
                    Créez une réservation et envoyez le lien d'accès au client
                  </p>
                </div>

                <div className="h-px bg-stone/60" />

                {/* 1. Apartment picker */}
                <div className="space-y-1.5">
                  <label className="text-sm font-medium text-ink/70">Appartement *</label>
                  <SearchableSelect
                    options={apartmentOptions}
                    value={roomId}
                    onChange={setRoomId}
                    placeholder="Sélectionner un appartement..."
                    emptyMessage={loading ? "Chargement..." : "Aucun appartement disponible"}
                  />
                </div>

                {/* 2. Access code */}
                <div className="space-y-1.5">
                  <label className="text-sm font-medium text-ink/70">Code d'accès *</label>
                  <input
                    value={accessCode}
                    onChange={(e) => setAccessCode(e.target.value)}
                    placeholder="Code généré dans TTLock"
                    required
                    className="w-full px-4 py-2.5 text-sm bg-white border border-stone/80 rounded-full transition-all hover:border-ink/20 focus:outline-none focus:ring-2 focus:ring-ink/10 font-mono"
                  />
                </div>

                {/* 3. Guest name */}
                <div className="space-y-1.5">
                  <label className="text-sm font-medium text-ink/70">Nom du client *</label>
                  <input
                    value={guestName}
                    onChange={(e) => setGuestName(e.target.value)}
                    placeholder="Prénom et nom"
                    required
                    className="w-full px-4 py-2.5 text-sm bg-white border border-stone/80 rounded-full transition-all hover:border-ink/20 focus:outline-none focus:ring-2 focus:ring-ink/10"
                  />
                </div>

                {/* 4. Phone */}
                <div className="space-y-1.5">
                  <label className="text-sm font-medium text-ink/70">Téléphone *</label>
                  <input
                    type="tel"
                    value={guestPhone}
                    onChange={(e) => setGuestPhone(e.target.value)}
                    placeholder="+212 6XX XX XX XX"
                    required
                    className="w-full px-4 py-2.5 text-sm bg-white border border-stone/80 rounded-full transition-all hover:border-ink/20 focus:outline-none focus:ring-2 focus:ring-ink/10"
                  />
                </div>

                {/* 5. Email */}
                <div className="space-y-1.5">
                  <label className="text-sm font-medium text-ink/70">Email *</label>
                  <input
                    type="email"
                    value={guestEmail}
                    onChange={(e) => setGuestEmail(e.target.value)}
                    placeholder="client@exemple.com"
                    required
                    className="w-full px-4 py-2.5 text-sm bg-white border border-stone/80 rounded-full transition-all hover:border-ink/20 focus:outline-none focus:ring-2 focus:ring-ink/10"
                  />
                  <p className="text-xs text-ink/30 ml-1">Canal d'envoi principal — requis pour la réception du lien</p>
                </div>

                {/* Errors */}
                {createError && (
                  <div className="flex items-center gap-2.5 bg-clay-mist border border-clay/20 rounded-2xl px-4 py-3 text-sm text-clay-dark">
                    <svg aria-hidden="true" className="w-4 h-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
                    </svg>
                    {createError}
                  </div>
                )}

                {/* Submit */}
                <button
                  type="submit"
                  disabled={creating || !roomId || !accessCode.trim() || !guestName.trim() || !guestEmail.trim() || !guestPhone.trim()}
                  className="w-full py-3 px-6 rounded-full bg-[#0F172A] text-white text-sm font-medium transition-all duration-300 disabled:opacity-30 disabled:cursor-not-allowed hover:bg-[#1e293b] active:scale-[0.98]"
                >
                  {creating ? (
                    <span className="flex items-center justify-center gap-2">
                      <svg aria-hidden="true" className="w-4 h-4 animate-spin" fill="none" viewBox="0 0 24 24">
                        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
                      </svg>
                      Envoi en cours...
                    </span>
                  ) : (
                    "Envoyer"
                  )}
                </button>
              </form>
            )}
          </div>
        )}

        {/* ─── VIEW: Réservations ─── */}
        {activeView === "reservations" && !error && (
          <div className="animate-reveal space-y-4">
            {/* Header + Filters */}
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="font-display italic text-2xl text-ink tracking-tight">Réservations</h2>
                  <p className="text-sm text-ink/40 mt-0.5">
                    {bookings.length} réservation{bookings.length !== 1 ? "s" : ""}
                    {bookingTotal > bookings.length ? ` sur ${bookingTotal}` : ""}
                  </p>
                </div>
                <button
                  onClick={load}
                  className="w-9 h-9 rounded-full border border-stone/70 flex items-center justify-center text-ink/30 hover:text-ink hover:border-ink/20 transition-all"
                  aria-label="Actualiser"
                >
                  <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M16.023 9.348h4.992v-.001M2.985 19.644v-4.992m0 0h4.992m-4.993 0l3.181 3.183a8.25 8.25 0 0013.803-3.7M4.031 9.865a8.25 8.25 0 0113.803-3.7l3.181 3.182" />
                  </svg>
                </button>
              </div>

              {/* Status filter pills */}
              <div className="flex items-center gap-2 overflow-x-auto pb-1 scrollbar-none">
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
                    className={`shrink-0 px-4 py-1.5 text-xs font-medium rounded-full transition-all ${
                      statusFilter === f.value
                        ? "bg-ink text-white"
                        : "bg-white text-ink/50 border border-stone/70 hover:border-ink/20 hover:text-ink"
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Action error */}
            {actionError && (
              <div className="flex items-center gap-2.5 bg-clay-mist border border-clay/20 rounded-2xl px-4 py-3 text-sm text-clay-dark">
                <svg aria-hidden="true" className="w-4 h-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
                </svg>
                <span className="flex-1">{actionError}</span>
                <button onClick={() => setActionError(null)} className="text-xs underline underline-offset-2">Ignorer</button>
              </div>
            )}

            {/* Loading */}
            {loading && <ListSkeleton rows={4} />}

            {/* Empty state */}
            {!loading && filteredBookings.length === 0 && (
              <div className="bg-white rounded-2xl shadow-sm border border-stone/70 p-10 text-center animate-reveal">
                <div className="w-14 h-14 rounded-full bg-stone/70 flex items-center justify-center mx-auto mb-4">
                  <svg aria-hidden="true" className="w-7 h-7 text-ink/20" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                </div>
                <p className="text-sm font-medium text-ink/70">
                  {statusFilter ? "Aucune réservation avec ce statut" : "Aucune réservation"}
                </p>
                <p className="text-xs text-ink/40 mt-1">
                  {statusFilter
                    ? "Essayez un autre filtre."
                    : "Créez votre première réservation depuis « Nouveau client »."}
                </p>
                <button
                  onClick={() => { setActiveView("nouveau-client"); setStatusFilter(""); }}
                  className="mt-5 px-5 py-2 rounded-full bg-ink text-white text-sm font-medium hover:bg-ink-light transition-all"
                >
                  Nouveau client
                </button>
              </div>
            )}

            {/* Booking list */}
            {!loading && filteredBookings.length > 0 && (
              <div className="space-y-2">
                {filteredBookings.map((b, idx) => {
                  const badge = STATUS_BADGE[b.status] || STATUS_BADGE.pending;
                  const isCancellable = b.status === "pending" || b.status === "link_sent" || b.status === "link_failed" || b.status === "link_opened";
                  const guestDisplay = [b.guest_first_name, b.guest_last_name].filter(Boolean).join(" ") || null;

                  return (
                    <div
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
                      className="bg-white rounded-2xl shadow-sm border border-stone/70 p-4 md:p-5 animate-rise transition-all hover:shadow-md cursor-pointer group"
                      style={{ animationDelay: `${idx * 30}ms` }}
                    >
                      <div className="flex items-start gap-3">
                        {/* Avatar */}
                        <div className="w-9 h-9 rounded-full bg-stone/70 flex items-center justify-center font-display text-xs text-ink/60 shrink-0 mt-0.5">
                          {guestDisplay
                            ? guestDisplay.split(" ").map((n) => n[0]).join("").slice(0, 2).toUpperCase()
                            : "?"}
                        </div>

                        <div className="flex-1 min-w-0">
                          {/* Row 1: Name + Room + Status */}
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="font-medium text-sm text-ink truncate">
                              {guestDisplay || b.guest_phone}
                            </span>
                            <span className="text-xs font-mono text-ink/30 bg-stone/60 rounded-full px-2 py-0.5">
                              {b.room_number}
                            </span>
                          </div>

                          {/* Row 2: Phone + Date */}
                          <div className="flex items-center gap-3 mt-1 text-xs text-ink/40">
                            <span className="flex items-center gap-1">
                              <svg aria-hidden="true" className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                                <path strokeLinecap="round" strokeLinejoin="round" d="M10.5 1.5H8.25A2.25 2.25 0 006 3.75v16.5a2.25 2.25 0 002.25 2.25h7.5A2.25 2.25 0 0018 20.25V3.75a2.25 2.25 0 00-2.25-2.25H13.5m-3 0V3h3V1.5m-3 0h3m-3 18.75h3" />
                              </svg>
                              {b.guest_phone}
                            </span>
                            <span>{formatDate(b.created_at)}</span>
                          </div>

                          {/* Row 3: Status badges */}
                          <div className="flex items-center gap-2 mt-2 flex-wrap">
                            <Badge variant={badge.variant} size="sm">{badge.label}</Badge>
                            {b.identity_verified && (
                              <Badge variant="success" size="sm">✓ ID vérifiée</Badge>
                            )}
                            {b.signed && (
                              <Badge variant="success" size="sm">✓ Signé</Badge>
                            )}
                            {/* Delivery channel */}
                            {b.delivery_status && (
                              <span className="text-[10px] font-medium text-ink/30 bg-stone/60 rounded-full px-2 py-0.5 flex items-center gap-1">
                                <svg aria-hidden="true" className="w-2.5 h-2.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                                  <path strokeLinecap="round" strokeLinejoin="round" d="M21.75 6.75v10.5a2.25 2.25 0 01-2.25 2.25h-15a2.25 2.25 0 01-2.25-2.25V6.75m19.5 0A2.25 2.25 0 0019.5 4.5h-15a2.25 2.25 0 00-2.25 2.25m19.5 0v.243a2.25 2.25 0 01-1.07 1.916l-7.5 4.615a2.25 2.25 0 01-2.36 0L3.32 8.91a2.25 2.25 0 01-1.07-1.916V6.75" />
                                </svg>
                                {DELIVERY_LABEL[b.delivery_status] || b.delivery_status}
                              </span>
                            )}
                          </div>
                        </div>

                        {/* Actions */}
                        {isCancellable && (
                          <div
                            className="flex items-center gap-1 shrink-0 ml-2"
                            onClick={(e) => e.stopPropagation()}
                            onKeyDown={(e) => e.stopPropagation()}
                          >
                            <button
                              onClick={() => handleCopyLink(b.booking_url, b.id)}
                              className="w-8 h-8 rounded-full flex items-center justify-center text-ink/30 hover:text-ink hover:bg-stone/60 transition-all"
                              title="Copier le lien"
                              aria-label="Copier le lien"
                            >
                              {copiedBookingId === b.id ? (
                                <svg aria-hidden="true" className="w-4 h-4 text-verde" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                                  <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                                </svg>
                              ) : (
                                <CopyIcon className="w-4 h-4" />
                              )}
                            </button>
                            <button
                              onClick={() => handleResend(b.id)}
                              className="w-8 h-8 rounded-full flex items-center justify-center text-ink/30 hover:text-ink hover:bg-stone/60 transition-all"
                              title="Renvoyer"
                              aria-label="Renvoyer"
                            >
                              <ResendIcon className="w-4 h-4" />
                            </button>
                            <button
                              onClick={() => handleCancel(b.id)}
                              className="w-8 h-8 rounded-full flex items-center justify-center text-clay/30 hover:text-clay hover:bg-clay-mist transition-all"
                              title="Annuler"
                              aria-label="Annuler"
                            >
                              <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                                <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                              </svg>
                            </button>
                          </div>
                        )}

                        {/* Cheveron détail */}
                        <div className="flex items-center shrink-0 ml-1 text-ink/20 group-hover:text-brass group-hover:translate-x-0.5 transition-all">
                          <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                            <path strokeLinecap="round" strokeLinejoin="round" d="M8.25 4.5l7.5 7.5-7.5 7.5" />
                          </svg>
                        </div>
                      </div>
                    </div>
                  );
                })}

                {/* Pagination — charger les pages suivantes */}
                {bookingTotal > bookings.length && (
                  <div className="flex justify-center pt-3">
                    <button
                      onClick={loadMore}
                      disabled={loadingMore}
                      className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full border border-stone/70 bg-white text-sm font-medium text-ink/60 hover:text-ink hover:border-brass/40 hover:shadow-sm transition-all disabled:opacity-50"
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
                          <span className="text-xs text-ink/30">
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
          <div className="animate-reveal space-y-4">
            <div>
              <h2 className="font-display italic text-2xl text-ink tracking-tight">Appartements</h2>
              <p className="text-sm text-ink/40 mt-0.5">
                {residenceApartments.length}/{apartments.length} appartement{apartments.length !== 1 ? "s" : ""} dans {selectedResidence}
              </p>
            </div>

            {/* Filtres : statut */}
            <div className="flex items-center gap-1.5 flex-wrap">
              {[
                { value: "", label: "Tous" },
                { value: "libre", label: "Libre" },
                { value: "occupe", label: "Occupé" },
              ].map((f) => (
                <button
                  key={f.value}
                  onClick={() => setOccupancyFilter(f.value)}
                  aria-pressed={occupancyFilter === f.value}
                  className={`px-3.5 py-1.5 rounded-full text-xs font-medium transition-all ${
                    occupancyFilter === f.value
                      ? "bg-ink text-white shadow-sm"
                      : "bg-white text-ink/50 border border-stone/70 hover:border-ink/20 hover:text-ink"
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>

            {/* Recherche d'occupant */}
            <div className="relative">
              <div className="flex items-center gap-2 px-3.5 py-2 bg-white border border-stone/70 rounded-full focus-within:ring-2 focus-within:ring-ink/10 transition-all">
                <SearchIcon className="w-4 h-4 text-ink/30 shrink-0" />
                <input
                  value={occupantQuery}
                  onChange={(e) => handleSearchOccupants(e.target.value)}
                  placeholder="Rechercher un occupant par numéro d'appartement..."
                  className="flex-1 text-sm text-ink placeholder:text-ink/30 bg-transparent outline-none"
                />
                {occupantSearching && (
                  <div className="w-4 h-4 border-2 border-ink/20 border-t-ink/60 rounded-full animate-spin" />
                )}
                {occupantQuery && !occupantSearching && (
                  <button
                    onClick={() => { setOccupantQuery(""); setOccupantResults(null); }}
                    className="text-ink/30 hover:text-ink transition-colors"
                    aria-label="Effacer la recherche"
                  >
                    <CloseIcon className="w-4 h-4" />
                  </button>
                )}
              </div>
              {/* Résultats de recherche occupant */}
              {occupantResults !== null && occupantQuery.trim() && (
                <div className="absolute z-20 mt-1.5 w-full bg-white border border-stone/70 rounded-2xl shadow-elevated overflow-hidden animate-reveal max-h-60 overflow-y-auto">
                  {occupantResults.length === 0 ? (
                    <p className="px-4 py-3 text-sm text-ink/40 text-center">Aucun occupant trouvé</p>
                  ) : (
                    occupantResults.map((r) => (
                      <div key={r.checkin_id ?? r.room.room_number} className="px-4 py-3 border-b border-stone/60 last:border-b-0">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-mono font-medium text-ink/40">App. {r.room.room_number}</span>
                          {r.occupant ? (
                            <span className={`text-[10px] font-medium rounded-full px-2 py-0.5 ${
                              r.checkin_status === "completed"
                                ? "bg-verde/5 text-verde-dark"
                                : "bg-brass/5 text-brass-dark"
                            }`}>
                              {r.checkin_status === "completed" ? "Terminé" : "Actif"}
                            </span>
                          ) : (
                            <span className="text-[10px] font-medium text-verde-dark bg-verde/5 rounded-full px-2 py-0.5">Libre</span>
                          )}
                        </div>
                        {r.occupant && (
                          <p className="text-sm text-ink/70 mt-1">
                            {r.occupant.first_name ?? ""} {r.occupant.last_name ?? ""}
                            {r.occupant.phone && <span className="text-ink/40 ml-2">{r.occupant.phone}</span>}
                          </p>
                        )}
                        {r.arrival_time && (
                          <p className="text-xs text-ink/30 mt-0.5">Arrivée le {formatDate(r.arrival_time)}</p>
                        )}
                      </div>
                    ))
                  )}
                </div>
              )}
            </div>

            <div className="flex items-center gap-2">
              <button
                onClick={() => {
                  setSelectedApartment({
                    id: "",
                    room_number: "",
                    floor: null,
                    is_active: true,
                    is_occupied: false,
                    address: null,
                    google_maps_url: null,
                    parking_info: null,
                    wifi_name: null,
                    wifi_password: null,
                    house_rules: null,
                    arrival_instructions: null,
                    residence_guide: null,
                    useful_contacts: null,
                    checkin_time: null,
                    checkout_time: null,
                    building_name: selectedResidence,
                    requires_identity_scan: true,
                    requires_signature: true,
                    access_code_reveal_mode: "after_identity",
                  });
                  setShowApartmentEdit(true);
                  setApartmentError(null);
                }}
                className="px-4 py-2 rounded-full bg-ink text-white text-xs font-medium hover:bg-ink-light transition-all flex items-center gap-1.5"
              >
                <svg aria-hidden="true" className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M12 4.5v15m7.5-7.5h-15" />
                </svg>
                Ajouter
              </button>
            </div>

            {loading ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {[1, 2, 3, 4].map((i) => (
                  <div key={i} className="bg-white rounded-2xl shadow-sm border border-stone/70 p-5 space-y-3">
                    <Skeleton className="h-4 w-24 rounded-full" />
                    <Skeleton className="h-3 w-full rounded" />
                    <Skeleton className="h-3 w-2/3 rounded" />
                  </div>
                ))}
              </div>
            ) : residenceApartments.length === 0 ? (
              <div className="bg-white rounded-2xl shadow-sm border border-stone/70 p-10 text-center">
                <p className="text-sm text-ink/70">Aucun appartement dans cette résidence</p>
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {residenceApartments.map((apt) => (
                  <div
                    key={apt.id}
                    className="bg-white rounded-2xl shadow-sm border border-stone/70 p-5 transition-all hover:shadow-md animate-rise"
                  >
                    {/* Header */}
                    <div className="flex items-start justify-between mb-3">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-mono font-medium text-ink/40 bg-stone/60 rounded-full px-2.5 py-1">
                          App. {apt.room_number}
                        </span>
                        <span className={`text-[10px] font-medium rounded-full px-2 py-0.5 ${
                          apt.is_occupied
                            ? "bg-clay-mist text-clay-dark"
                            : "bg-verde/5 text-verde-dark"
                        }`}>
                          {apt.is_occupied ? "Occupé" : "Libre"}
                        </span>
                      </div>
                      <button
                        onClick={() => handleEditApartment(apt)}
                        className="text-xs font-medium text-ink/40 hover:text-ink transition-colors px-2.5 py-1 rounded-full hover:bg-stone/60"
                      >
                        Modifier
                      </button>
                    </div>

                    {/* Details */}
                    <div className="space-y-1.5 text-xs text-ink/50">
                      {apt.address && (
                        <p className="flex items-center gap-1.5 truncate">
                          <svg aria-hidden="true" className="w-3 h-3 shrink-0 text-ink/25" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                            <path strokeLinecap="round" strokeLinejoin="round" d="M15 10.5a3 3 0 11-6 0 3 3 0 016 0z" />
                            <path strokeLinecap="round" strokeLinejoin="round" d="M19.5 10.5c0 7.142-7.5 11.25-7.5 11.25S4.5 17.642 4.5 10.5a7.5 7.5 0 1115 0z" />
                          </svg>
                          {apt.address}
                        </p>
                      )}
                      <div className="flex items-center gap-3">
                        {apt.checkin_time && <span>Arrivée {apt.checkin_time}</span>}
                        {apt.checkout_time && <span>Départ {apt.checkout_time}</span>}
                        {apt.floor && <span>Étage {apt.floor}</span>}
                      </div>
                      {apt.wifi_name && (
                        <p className="flex items-center gap-1.5 truncate">
                          <svg aria-hidden="true" className="w-3 h-3 shrink-0 text-ink/25" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                            <path strokeLinecap="round" strokeLinejoin="round" d="M8.288 15.038a5.25 5.25 0 017.424 0M5.106 11.856c3.807-3.808 9.98-3.808 13.788 0M1.924 8.674c5.565-5.565 14.587-5.565 20.152 0M12.53 18.22l-.53.53-.53-.53a.75.75 0 011.06 0z" />
                          </svg>
                          {apt.wifi_name}
                          {apt.wifi_password && <span className="text-ink/25">••••</span>}
                        </p>
                      )}
                    </div>

                    {/* Tags */}
                    <div className="flex items-center gap-1.5 mt-3 pt-3 border-t border-stone/60">
                      {apt.parking_info && (
                        <span className="text-[10px] font-medium text-ink/30 bg-stone/60 rounded-full px-2 py-0.5">Parking</span>
                      )}
                      {apt.requires_identity_scan && (
                        <span className="text-[10px] font-medium text-verde/40 bg-verde/5 rounded-full px-2 py-0.5">Scan ID</span>
                      )}
                      {apt.requires_signature && (
                        <span className="text-[10px] font-medium text-brass/40 bg-brass/5 rounded-full px-2 py-0.5">Signature</span>
                      )}
                      {apt.access_code_reveal_mode === "immediate" && (
                        <span className="text-[10px] font-medium text-ink/30 bg-stone/60 rounded-full px-2 py-0.5">Code visible</span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* ── Apartment Edit Modal ── */}
            {showApartmentEdit && selectedApartment && (
              <div className="fixed inset-0 z-50 flex items-start justify-center pt-12 pb-12 overflow-y-auto bg-ink/20 backdrop-blur-sm animate-reveal">
                <div className="bg-white rounded-2xl shadow-elevated border border-stone/70 w-full max-w-lg mx-4 overflow-y-auto max-h-[calc(100vh-6rem)]">
                  <form onSubmit={handleSaveApartment} className="p-6 space-y-4">
                    {/* Header */}
                    <div className="flex items-center justify-between">
                      <h3 className="font-display italic text-lg text-ink tracking-tight">
                        {selectedApartment.id ? `Appartement ${selectedApartment.room_number}` : "Nouvel appartement"}
                      </h3>
                      <button
                        type="button"
                        onClick={() => setShowApartmentEdit(false)}
                        className="w-8 h-8 rounded-full border border-stone/70 flex items-center justify-center text-ink/30 hover:text-ink hover:border-ink/20 transition-all"
                        aria-label="Fermer"
                      >
                        <CloseIcon className="w-4 h-4" />
                      </button>
                    </div>
                    <div className="h-px bg-stone/60" />

                    {/* Identification */}
                    <div className="space-y-3">
                      <p className="text-[11px] font-semibold text-ink/40 uppercase tracking-wider">Identification</p>
                      <div className="grid grid-cols-3 gap-3">
                        <label className="flex flex-col gap-1 text-sm">
                          <span className="text-ink/60">Résidence</span>
                          <select
                            value={selectedApartment.building_name ?? ""}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, building_name: e.target.value || null })}
                            className="w-full px-3 py-2 text-sm bg-white border border-stone/70 rounded-full focus:outline-none focus:ring-2 focus:ring-ink/10"
                          >
                            <option value="">—</option>
                            {buildings.map((b) => (
                              <option key={b.name} value={b.name}>{b.name}</option>
                            ))}
                          </select>
                        </label>
                        <label className="flex flex-col gap-1 text-sm">
                          <span className="text-ink/60">Appartement</span>
                          <input
                            value={selectedApartment.room_number}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, room_number: e.target.value })}
                            placeholder="A101"
                            className="w-full px-3 py-2 text-sm bg-white border border-stone/70 rounded-full focus:outline-none focus:ring-2 focus:ring-ink/10"
                          />
                        </label>
                        <label className="flex flex-col gap-1 text-sm">
                          <span className="text-ink/60">Étage</span>
                          <input
                            value={selectedApartment.floor ?? ""}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, floor: e.target.value || null })}
                            className="w-full px-3 py-2 text-sm bg-white border border-stone/70 rounded-full focus:outline-none focus:ring-2 focus:ring-ink/10"
                          />
                        </label>
                      </div>
                    </div>

                    {/* Times */}
                    <div className="space-y-3">
                      <p className="text-[11px] font-semibold text-ink/40 uppercase tracking-wider">Accès</p>
                      <div className="grid grid-cols-2 gap-3">
                        <label className="flex flex-col gap-1 text-sm">
                          <span className="text-ink/60">Arrivée</span>
                          <input
                            value={selectedApartment.checkin_time ?? ""}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, checkin_time: e.target.value || null })}
                            placeholder="15:00"
                            className="w-full px-3 py-2 text-sm bg-white border border-stone/70 rounded-full focus:outline-none focus:ring-2 focus:ring-ink/10"
                          />
                        </label>
                        <label className="flex flex-col gap-1 text-sm">
                          <span className="text-ink/60">Départ</span>
                          <input
                            value={selectedApartment.checkout_time ?? ""}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, checkout_time: e.target.value || null })}
                            placeholder="11:00"
                            className="w-full px-3 py-2 text-sm bg-white border border-stone/70 rounded-full focus:outline-none focus:ring-2 focus:ring-ink/10"
                          />
                        </label>
                      </div>
                    </div>

                    {/* Address */}
                    <div className="space-y-3">
                      <p className="text-[11px] font-semibold text-ink/40 uppercase tracking-wider">Localisation</p>
                      <label className="flex flex-col gap-1 text-sm">
                        <span className="text-ink/60">Adresse</span>
                        <input
                          value={selectedApartment.address ?? ""}
                          onChange={(e) => setSelectedApartment({ ...selectedApartment, address: e.target.value || null })}
                          className="w-full px-3 py-2 text-sm bg-white border border-stone/70 rounded-full focus:outline-none focus:ring-2 focus:ring-ink/10"
                        />
                      </label>
                      <label className="flex flex-col gap-1 text-sm">
                        <span className="text-ink/60">Google Maps</span>
                        <input
                          value={selectedApartment.google_maps_url ?? ""}
                          onChange={(e) => setSelectedApartment({ ...selectedApartment, google_maps_url: e.target.value || null })}
                          placeholder="https://maps.google.com/..."
                          className="w-full px-3 py-2 text-sm bg-white border border-stone/70 rounded-full focus:outline-none focus:ring-2 focus:ring-ink/10"
                        />
                      </label>
                      <label className="flex flex-col gap-1 text-sm">
                        <span className="text-ink/60">Parking</span>
                        <input
                          value={selectedApartment.parking_info ?? ""}
                          onChange={(e) => setSelectedApartment({ ...selectedApartment, parking_info: e.target.value || null })}
                          placeholder="Place n°12, parking souterrain"
                          className="w-full px-3 py-2 text-sm bg-white border border-stone/70 rounded-full focus:outline-none focus:ring-2 focus:ring-ink/10"
                        />
                      </label>
                    </div>

                    {/* WiFi */}
                    <div className="space-y-3">
                      <p className="text-[11px] font-semibold text-ink/40 uppercase tracking-wider">WiFi</p>
                      <div className="grid grid-cols-2 gap-3">
                        <label className="flex flex-col gap-1 text-sm">
                          <span className="text-ink/60">Réseau</span>
                          <input
                            value={selectedApartment.wifi_name ?? ""}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, wifi_name: e.target.value || null })}
                            className="w-full px-3 py-2 text-sm bg-white border border-stone/70 rounded-full focus:outline-none focus:ring-2 focus:ring-ink/10"
                          />
                        </label>
                        <label className="flex flex-col gap-1 text-sm">
                          <span className="text-ink/60">Mot de passe</span>
                          <input
                            value={selectedApartment.wifi_password ?? ""}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, wifi_password: e.target.value || null })}
                            className="w-full px-3 py-2 text-sm bg-white border border-stone/70 rounded-full focus:outline-none focus:ring-2 focus:ring-ink/10"
                          />
                        </label>
                      </div>
                    </div>

                    {/* Contacts utiles */}
                    <div className="space-y-3">
                      <p className="text-[11px] font-semibold text-ink/40 uppercase tracking-wider">Contacts utiles</p>
                      <label className="flex flex-col gap-1 text-sm">
                        <span className="text-ink/60">Gardien, ménage, service technique…</span>
                        <textarea
                          value={selectedApartment.useful_contacts ?? ""}
                          onChange={(e) => setSelectedApartment({ ...selectedApartment, useful_contacts: e.target.value || null })}
                          rows={3}
                          placeholder={'ex. Gardien : Ahmed, +212 6XX XX XX XX\nMénage : Nadia, +212 6XX XX XX XX\nUrgences technique : +212 5XX XX XX XX'}
                          className="w-full px-3 py-2 text-sm bg-white border border-stone/70 rounded-2xl focus:outline-none focus:ring-2 focus:ring-ink/10 resize-none"
                        />
                      </label>
                    </div>

                    {/* Rules */}
                    <div className="space-y-3">
                      <p className="text-[11px] font-semibold text-ink/40 uppercase tracking-wider">Règles et guides</p>
                      <label className="flex flex-col gap-1 text-sm">
                        <span className="text-ink/60">Règlement intérieur</span>
                        <textarea
                          value={selectedApartment.house_rules ?? ""}
                          onChange={(e) => setSelectedApartment({ ...selectedApartment, house_rules: e.target.value || null })}
                          rows={2}
                          className="w-full px-3 py-2 text-sm bg-white border border-stone/70 rounded-2xl focus:outline-none focus:ring-2 focus:ring-ink/10 resize-none"
                        />
                      </label>
                      <label className="flex flex-col gap-1 text-sm">
                        <span className="text-ink/60">Instructions d'arrivée</span>
                        <textarea
                          value={selectedApartment.arrival_instructions ?? ""}
                          onChange={(e) => setSelectedApartment({ ...selectedApartment, arrival_instructions: e.target.value || null })}
                          rows={2}
                          className="w-full px-3 py-2 text-sm bg-white border border-stone/70 rounded-2xl focus:outline-none focus:ring-2 focus:ring-ink/10 resize-none"
                        />
                      </label>
                      <label className="flex flex-col gap-1 text-sm">
                        <span className="text-ink/60">Guide de la résidence</span>
                        <textarea
                          value={selectedApartment.residence_guide ?? ""}
                          onChange={(e) => setSelectedApartment({ ...selectedApartment, residence_guide: e.target.value || null })}
                          rows={2}
                          className="w-full px-3 py-2 text-sm bg-white border border-stone/70 rounded-2xl focus:outline-none focus:ring-2 focus:ring-ink/10 resize-none"
                        />
                      </label>
                    </div>

                    {/* Toggles */}
                    <div className="space-y-3">
                      <p className="text-[11px] font-semibold text-ink/40 uppercase tracking-wider">Options</p>
                      <div className="flex flex-wrap items-center gap-4">
                        <label className="flex items-center gap-2 text-sm cursor-pointer">
                          <input
                            type="checkbox"
                            checked={selectedApartment.requires_identity_scan}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, requires_identity_scan: e.target.checked })}
                            className="rounded border-stone/70 text-ink focus:ring-ink/20"
                          />
                          <span className="text-ink/70">Scan d'identité obligatoire</span>
                        </label>
                        <label className="flex items-center gap-2 text-sm cursor-pointer">
                          <input
                            type="checkbox"
                            checked={selectedApartment.requires_signature}
                            onChange={(e) => setSelectedApartment({ ...selectedApartment, requires_signature: e.target.checked })}
                            className="rounded border-stone/70 text-ink focus:ring-ink/20"
                          />
                          <span className="text-ink/70">Signature obligatoire</span>
                        </label>
                      </div>
                    </div>

                    {apartmentError && (
                      <div className="flex items-center gap-2.5 bg-clay-mist border border-clay/20 rounded-2xl px-4 py-3 text-sm text-clay-dark">
                        <svg aria-hidden="true" className="w-4 h-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                          <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
                        </svg>
                        {apartmentError}
                      </div>
                    )}

                    <div className="flex items-center justify-end gap-3 pt-2">
                      <button
                        type="button"
                        onClick={() => setShowApartmentEdit(false)}
                        className="px-5 py-2.5 rounded-full border border-stone/70 text-sm text-ink/50 hover:text-ink hover:bg-stone/60 transition-all"
                      >
                        Annuler
                      </button>
                      <button
                        type="submit"
                        disabled={savingApartment}
                        className="px-5 py-2.5 rounded-full bg-ink text-white text-sm font-medium hover:bg-ink-light transition-all disabled:opacity-40"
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

        {/* ─── VIEW: Paramètres ─── */}
        {activeView === "parametres" && !error && (
          <div className="animate-reveal space-y-6">
            <div>
              <h2 className="font-display italic text-2xl text-ink tracking-tight">Paramètres</h2>
              <p className="text-sm text-ink/40 mt-0.5">Informations générales de la résidence</p>
            </div>

            {settingsLoading && (
              <div className="bg-white rounded-2xl shadow-sm border border-stone/70 p-6 space-y-4">
                <Skeleton className="h-4 w-32 rounded-full" />
                <Skeleton className="h-10 w-full rounded-full" />
                <Skeleton className="h-10 w-full rounded-full" />
              </div>
            )}

            {settings && !settingsLoading && (
              <SettingsInline
                settings={settings}
                onRefresh={load}
              />
            )}

            {/* Language section placeholder */}
            <div className="bg-white rounded-2xl shadow-sm border border-stone/70 p-6 space-y-3">
              <h3 className="text-sm font-semibold text-ink/60">Langues de la page client</h3>
              <p className="text-xs text-ink/40">
                Les traductions sont disponibles en français, anglais, espagnol, allemand et arabe.
                La détection automatique de la langue du navigateur est active.
              </p>
              <div className="flex items-center gap-2 flex-wrap">
                {["Français", "English", "Español", "Deutsch", "العربية"].map((lang) => (
                  <span key={lang} className="px-3 py-1 text-xs rounded-full bg-stone/70 text-ink/50">
                    {lang}
                  </span>
                ))}
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

// ──────────────────────────────────────────────
//  Settings Inline Component
// ──────────────────────────────────────────────

function SettingsInline({
  settings,
  onRefresh,
}: {
  settings: ResidenceSettings;
  onRefresh: () => void;
}) {
  const [form, setForm] = useState({
    name: settings.name ?? "",
    logo_url: settings.logo_url ?? null as string | null,
    welcome_message: settings.welcome_message ?? "",
    reception_phone: settings.reception_phone ?? "",
    whatsapp_number: settings.whatsapp_number ?? "",
    emergency_contact: settings.emergency_contact ?? "",
  });
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  async function handleLogoUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    try {
      const result = await api.uploadResidenceLogo(file);
      setForm((prev) => ({ ...prev, logo_url: result.logo_url }));
      setStatus("saved");
      setTimeout(() => setStatus(null), 3000);
    } catch {
      setStatus("error");
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setStatus(null);
    try {
      await api.updateMyResidence(form);
      setStatus("saved");
      setTimeout(() => setStatus(null), 3000);
      onRefresh();
    } catch {
      setStatus("error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-4">
      {/* Logo upload */}
      <div className="bg-white rounded-2xl shadow-sm border border-stone/70 p-6">
        <div className="flex items-center gap-4">
          {form.logo_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={form.logo_url} alt="Logo" className="h-16 w-16 rounded-2xl object-contain border border-stone/70 bg-stone" />
          ) : (
            <div className="h-16 w-16 rounded-2xl border-2 border-dashed border-stone/70 flex items-center justify-center bg-stone/50">
              <svg aria-hidden="true" className="w-6 h-6 text-ink/20" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 15.75l5.159-5.159a2.25 2.25 0 013.182 0l5.159 5.159m-1.5-1.5l1.409-1.41a2.25 2.25 0 013.182 0l2.909 2.91m-18 3.75h16.5a1.5 1.5 0 001.5-1.5V6a1.5 1.5 0 00-1.5-1.5H3.75A1.5 1.5 0 002.25 6v12a1.5 1.5 0 001.5 1.5zm10.5-11.25h.008v.008h-.008V8.25zm.375 0a.375.375 0 11-.75 0 .375.375 0 01.75 0z" />
              </svg>
            </div>
          )}
          <div>
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              className="px-4 py-2 rounded-full border border-stone/70 text-sm text-ink/60 hover:text-ink hover:bg-stone/60 transition-all disabled:opacity-40"
              disabled={uploading}
            >
              {uploading ? "Téléchargement..." : "Changer le logo"}
            </button>
            <p className="text-xs text-ink/30 mt-1">PNG ou JPG, max 5 Mo</p>
            <input ref={fileRef} type="file" accept="image/*" onChange={handleLogoUpload} className="hidden" />
          </div>
        </div>
      </div>

      <form onSubmit={handleSave} className="bg-white rounded-2xl shadow-sm border border-stone/70 p-6 space-y-4">
      <label className="flex flex-col gap-1 text-sm">
        <span className="font-medium text-ink/60">Nom de la résidence</span>
        <input
          value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
          className="w-full px-4 py-2.5 text-sm bg-white border border-stone/70 rounded-full focus:outline-none focus:ring-2 focus:ring-ink/10"
        />
      </label>

      <label className="flex flex-col gap-1 text-sm">
        <span className="font-medium text-ink/60">Message de bienvenue</span>
        <textarea
          value={form.welcome_message}
          onChange={(e) => setForm({ ...form, welcome_message: e.target.value })}
          rows={2}
          placeholder='ex. "Bienvenue dans votre résidence !"'
          className="w-full px-4 py-2.5 text-sm bg-white border border-stone/70 rounded-2xl focus:outline-none focus:ring-2 focus:ring-ink/10 resize-none"
        />
      </label>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-medium text-ink/60">Téléphone d'accueil</span>
          <input
            value={form.reception_phone}
            onChange={(e) => setForm({ ...form, reception_phone: e.target.value })}
            placeholder="+212 5XX XX XX XX"
            className="w-full px-4 py-2.5 text-sm bg-white border border-stone/70 rounded-full focus:outline-none focus:ring-2 focus:ring-ink/10"
          />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-medium text-ink/60">WhatsApp</span>
          <input
            value={form.whatsapp_number}
            onChange={(e) => setForm({ ...form, whatsapp_number: e.target.value })}
            placeholder="+212 6XX XX XX XX"
            className="w-full px-4 py-2.5 text-sm bg-white border border-stone/70 rounded-full focus:outline-none focus:ring-2 focus:ring-ink/10"
          />
        </label>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-medium text-ink/60">Contact d'urgence</span>
          <input
            value={form.emergency_contact}
            onChange={(e) => setForm({ ...form, emergency_contact: e.target.value })}
            placeholder="+212 6XX XX XX XX"
            className="w-full px-4 py-2.5 text-sm bg-white border border-stone/70 rounded-full focus:outline-none focus:ring-2 focus:ring-ink/10"
          />
        </label>
      </div>

        {/* Save feedback */}
        <div className="flex items-center justify-between pt-2">
          <div>
            {status === "saved" && (
              <span className="flex items-center gap-1.5 text-sm text-verde">
                <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                </svg>
                Enregistré
              </span>
            )}
            {status === "error" && (
              <span className="text-sm text-clay-dark">Erreur lors de l'enregistrement</span>
            )}
          </div>
          <button
            type="submit"
            disabled={saving}
            className="px-5 py-2.5 rounded-full bg-ink text-white text-sm font-medium hover:bg-ink-light transition-all disabled:opacity-40"
          >
            {saving ? "Enregistrement..." : "Enregistrer"}
          </button>
        </div>
      </form>
    </div>
  );
}
