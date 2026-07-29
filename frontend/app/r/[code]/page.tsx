"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { api, ResidencePublic, BookingPublicOut } from "@/lib/api";
import { useI18n } from "@/lib/i18n/I18nProvider";
import LanguageSelector from "@/components/LanguageSelector";

// ── Helper: détecte si c'est un lien de réservation vs QR code ──
function isBookingLink(code: string): boolean {
  // Les QR codes sont plus courts (< 12 chars typiquement)
  // Les link_tokens sont des tokens URL-safe de 24+ chars
  return code.length >= 20;
}

export default function WelcomePage({ params }: { params: { code: string } }) {
  const { t } = useI18n();
  const [hotel, setHotel] = useState<ResidencePublic | null>(null);
  const [booking, setBooking] = useState<BookingPublicOut | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [isBooking, setIsBooking] = useState(false);
  const [showAccessCode, setShowAccessCode] = useState(false);
  const [showAllInfo, setShowAllInfo] = useState(false);

  useEffect(() => {
    const code = params.code;
    const bookingLikely = isBookingLink(code);

    if (bookingLikely) {
      setIsBooking(true);
      api
        .resolveBookingLink(code)
        .then((data) => {
          setBooking(data);
          // Montrer le code seulement si :
          // 1. scan d'identité optionnel (pas de fonctionnalité ID), OU
          // 2. le client a déjà fait le scan (statut avancé)
          // → Le code n'est JAMAIS montré immédiatement (client Salamanca §5)
          const alreadyScanned = ["identity_verified", "signed", "completed"].includes(data.status);
          if (
            !data.requires_identity_scan ||
            alreadyScanned
          ) {
            setShowAccessCode(true);
          }
          setShowAllInfo(alreadyScanned || !data.requires_identity_scan);
        })
        .catch(() => setResidence(null))
        .finally(() => setLoaded(true));
    } else {
      setIsBooking(false);
      api
        .resolveRoomCode(code)
        .then(setHotel)
        .catch(() => setResidence(null))
        .finally(() => setLoaded(true));
    }
  }, [params.code]);

  if (!loaded) {
    return (
      <main className="min-h-screen bg-stone flex items-center justify-center p-6">
        <div className="flex flex-col items-center gap-5">
          <div className="w-12 h-12 rounded-full border-2 border-brass/30 border-t-brass animate-spin" />
          <p className="text-ink/40 text-sm font-mono tracking-widest animate-pulse-soft">CHARGEMENT</p>
        </div>
      </main>
    );
  }

  // ── Lien invalide ──
  if (!hotel && !booking) {
    return (
      <main className="min-h-screen bg-stone flex items-center justify-center p-6">
        <div className="text-center max-w-sm animate-reveal">
          <div className="w-24 h-24 mx-auto rounded-full bg-clay-mist flex items-center justify-center mb-6">
            <svg className="w-12 h-12 text-clay" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </div>
          <p className="text-ink/70 text-lg font-display">{t("qr_invalid")}</p>
          <p className="text-ink/40 text-sm mt-2">Veuillez contacter votre hôte.</p>
        </div>
      </main>
    );
  }

  // ── Booking link (nouveau flux) ──
  if (booking) {
    const aptInfoItems = [
      ...(booking.wifi_name
        ? [{
            icon: (
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M8.288 15.038a5.25 5.25 0 017.424 0M5.106 11.856c3.807-3.808 9.98-3.808 13.788 0M1.924 8.674c5.565-5.565 14.587-5.565 20.152 0M12.53 18.22l-.53.53-.53-.53a.75.75 0 011.06 0z" />
              </svg>
            ),
            label: t("wifi"),
            value: (
              <div className="text-right">
                <p className="font-medium text-ink">{booking.wifi_name}</p>
                {booking.wifi_password && (
                  <p className="text-xs text-ink/40 font-mono mt-0.5">{booking.wifi_password}</p>
                )}
              </div>
            ),
          }]
        : []),
      ...(booking.address
        ? [{
            icon: (
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M15 10.5a3 3 0 11-6 0 3 3 0 016 0z" />
                <path strokeLinecap="round" strokeLinejoin="round" d="M19.5 10.5c0 7.142-7.5 11.25-7.5 11.25S4.5 17.642 4.5 10.5a7.5 7.5 0 1115 0z" />
              </svg>
            ),
            label: t("welcome_title", { hotel: "" }).includes("Adresse") ? "Adresse" : "Adresse",
            value: <p className="font-medium text-ink text-right">{booking.address}</p>,
          }]
        : []),
      ...(booking.parking_info
        ? [{
            icon: (
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M8.25 18.75a1.5 1.5 0 01-3 0m3 0a1.5 1.5 0 00-3 0m3 0h6m-9 0H3.375a1.125 1.125 0 01-1.125-1.125V14.25m17.25 4.5a1.5 1.5 0 01-3 0m3 0a1.5 1.5 0 00-3 0m3 0h1.125c.621 0 1.129-.504 1.09-1.124a17.902 17.902 0 00-3.213-9.193 2.056 2.056 0 00-1.58-.86H14.25M16.5 18.75h-2.25m0-11.177v-.958c0-.568-.422-1.048-.987-1.106a48.554 48.554 0 00-10.026 0 1.106 1.106 0 00-.987 1.106v7.635m12-6.677v6.677m0 4.5v-4.5m0 0h-12" />
              </svg>
            ),
            label: "Parking",
            value: <p className="font-medium text-ink text-right">{booking.parking_info}</p>,
          }]
        : []),
      ...(booking.checkin_time
        ? [{
            icon: (
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M12 6v6h4.5m4.5 0a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
            ),
            label: "Arrivée",
            value: <p className="font-medium text-ink">{booking.checkin_time}</p>,
          }]
        : []),
      ...(booking.checkout_time
        ? [{
            icon: (
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
            ),
            label: "Départ",
            value: <p className="font-medium text-ink">{booking.checkout_time}</p>,
          }]
        : []),
      ...(booking.house_rules
        ? [{
            icon: (
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75m-3-7.036A11.959 11.959 0 013.598 6 11.99 11.99 0 003 9.749c0 5.592 3.824 10.29 9 11.623 5.176-1.332 9-6.03 9-11.622 0-1.31-.21-2.571-.598-3.751h-.152c-3.196 0-6.1-1.248-8.25-3.285z" />
              </svg>
            ),
            label: "Règles",
            value: <p className="font-medium text-ink text-right text-sm">{booking.house_rules}</p>,
          }]
        : []),
      ...(booking.residence_guide
        ? [{
            icon: (
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M12 6.042A8.967 8.967 0 006 3.75c-1.052 0-2.062.18-3 .512v14.25A8.987 8.987 0 016 18c2.305 0 4.408.867 6 2.292m0-14.25a8.966 8.966 0 016-2.292c1.052 0 2.062.18 3 .512v14.25A8.987 8.987 0 0018 18a8.967 8.967 0 00-6 2.292m0-14.25v14.25" />
              </svg>
            ),
            label: "Guide",
            value: <p className="font-medium text-ink text-right text-sm">{booking.residence_guide}</p>,
          }]
        : []),
      ...(booking.reception_phone
        ? [{
            icon: (
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 6.75c0 8.284 6.716 15 15 15h2.25a2.25 2.25 0 002.25-2.25v-1.372c0-.516-.351-.966-.852-1.091l-4.423-1.106c-.44-.11-.902.055-1.173.417l-.97 1.293c-.282.376-.769.542-1.21.38a12.035 12.035 0 01-7.143-7.143c-.162-.441.004-.928.38-1.21l1.293-.97c.363-.271.527-.734.417-1.173L6.963 3.102a1.125 1.125 0 00-1.091-.852H4.5A2.25 2.25 0 002.25 4.5v2.25z" />
              </svg>
            ),
            label: t("reception"),
            value: <p className="font-medium text-ink">{booking.reception_phone}</p>,
          }]
        : []),
      ...(booking.emergency_contact
        ? [{
            icon: (
              <svg className="w-5 h-5 text-clay" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
              </svg>
            ),
            label: t("emergency"),
            value: <p className="font-medium text-ink">{booking.emergency_contact}</p>,
          }]
        : []),
    ].filter(Boolean);

    return (
      <main className="min-h-screen bg-stone bg-wax-pattern">
        <div className="h-1 bg-seal-gradient opacity-80" />

        <div className="px-6 py-8 max-w-lg mx-auto animate-reveal">
          {/* Language selector */}
          <div className="flex justify-end mb-8">
            <div className="bg-linen/90 backdrop-blur rounded-seal-full px-3 py-1.5 shadow-warm border border-stone/60">
              <LanguageSelector />
            </div>
          </div>

          {/* Booking header */}
          <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-8 text-center mb-6 seal-stamp">
            {booking.residence_logo_url ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={booking.residence_logo_url} alt={booking.residence_name} className="h-16 mx-auto mb-5" />
            ) : (
              <div className="seal-ring w-16 h-16 mx-auto mb-5">
                <svg className="w-8 h-8 text-brass" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 21h19.5m-18-18v18m10.5-18v18m6-13.5V21M6.75 6.75h.75m-.75 3h.75m-.75 3h.75m3-6h.75m-.75 3h.75m-.75 3h.75M6.75 21v-3.375c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21" />
                </svg>
              </div>
            )}
            <h1 className="text-2xl md:text-3xl font-display italic text-ink tracking-tight leading-tight">
              {t("welcome_title", { hotel: booking.residence_name })}
            </h1>
            {booking.welcome_message && (
              <>
                <div className="divider-wax mt-5 mb-4">
                  <div className="divider-wax-dot" />
                </div>
                <p className="text-ink/60 text-sm leading-relaxed font-light">{booking.welcome_message}</p>
              </>
            )}
          </div>

          {/* Access code */}
          {booking.access_code && (
            <div className="bg-linen rounded-seal-lg shadow-elevated border border-verde/30 p-6 text-center mb-6">
              <p className="text-xs text-ink/40 font-medium uppercase tracking-wider mb-1">
                Votre code d'accès
              </p>
              {showAccessCode ? (
                <p className="text-3xl font-mono font-bold text-verde-dark tracking-[0.2em]">
                  {booking.access_code}
                </p>
              ) : (
                <div>
                  <p className="text-sm text-brass font-medium mb-3">
                    Scannez votre pièce d'identité pour débloquer le code
                  </p>
                  <Link
                    href={`/r/${params.code}/checkin/identity?checkin_id=${booking.booking_id}&requires_signature=${booking.requires_signature}`}
                    className="inline-block bg-brass hover:bg-brass-dark text-linen font-medium py-3 px-8 rounded-seal transition-all"
                  >
                    Scanner mon ID
                  </Link>
                </div>
              )}
            </div>
          )}

          {/* Apartment info — masqué jusqu'au scan ID */}
          {showAllInfo ? (
            <>
          {/* Google Maps link */}
          {booking.google_maps_url && (
            <a
              href={booking.google_maps_url}
              target="_blank"
              rel="noreferrer"
              className="block w-full text-center bg-brass hover:bg-brass-dark text-linen font-medium py-3 rounded-seal transition-all mb-6 shadow-button active:scale-[0.98]"
            >
              <span className="inline-flex items-center gap-2">
                <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M15 10.5a3 3 0 11-6 0 3 3 0 016 0z" />
                  <path strokeLinecap="round" strokeLinejoin="round" d="M19.5 10.5c0 7.142-7.5 11.25-7.5 11.25S4.5 17.642 4.5 10.5a7.5 7.5 0 1115 0z" />
                </svg>
                Voir sur Google Maps
              </span>
            </a>
          )}

          {/* Info sections */}
          {aptInfoItems.length > 0 && (
            <div className="space-y-2 mb-8">
              {aptInfoItems.map((item, idx) => (
                <div
                  key={idx}
                  className="bg-linen rounded-seal px-4 py-3.5 flex items-center justify-between shadow-card border border-stone/70 card-hover"
                >
                  <div className="flex items-center gap-3">
                    <div className="seal-ring w-9 h-9">
                      <span className="text-brass/70">{item.icon}</span>
                    </div>
                    <span className="text-sm text-ink/50">{item.label}</span>
                  </div>
                  <div className="text-sm">{item.value}</div>
                </div>
              ))}
            </div>
          )}
            </>
          ) : (
            <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-6 text-center mb-6">
              <p className="text-sm text-ink/50">
                Scannez votre pièce d&apos;identité pour accéder à toutes les informations de votre appartement.
              </p>
            </div>
          )}

          {/* Footer */}
          <footer className="mt-10 text-center text-xs text-ink/30">
            <Link href="/terms" target="_blank" className="hover:text-ink/60 underline underline-offset-2 transition-colors">
              {t("step_sign_terms_link")}
            </Link>
            <span className="mx-2 text-ink/20">&middot;</span>
            <Link href="/privacy" target="_blank" className="hover:text-ink/60 underline underline-offset-2 transition-colors">
              {t("step_sign_privacy_link")}
            </Link>
          </footer>
        </div>
      </main>
    );
  }

  // ── QR code flow (ancien flux) ──
  const infoItems = [
    ...(hotel!.reception_phone
      ? [{
          icon: (
            <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 6.75c0 8.284 6.716 15 15 15h2.25a2.25 2.25 0 002.25-2.25v-1.372c0-.516-.351-.966-.852-1.091l-4.423-1.106c-.44-.11-.902.055-1.173.417l-.97 1.293c-.282.376-.769.542-1.21.38a12.035 12.035 0 01-7.143-7.143c-.162-.441.004-.928.38-1.21l1.293-.97c.363-.271.527-.734.417-1.173L6.963 3.102a1.125 1.125 0 00-1.091-.852H4.5A2.25 2.25 0 002.25 4.5v2.25z" />
            </svg>
          ),
          label: t("reception"),
          value: <p className="font-medium text-ink">{hotel!.reception_phone}</p>,
        }]
      : []),
    ...(hotel!.emergency_contact
      ? [{
          icon: (
            <svg className="w-5 h-5 text-clay" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
            </svg>
          ),
          label: t("emergency"),
          value: <p className="font-medium text-ink">{hotel!.emergency_contact}</p>,
        }]
      : []),
  ];

  return (
    <main className="min-h-screen bg-stone bg-wax-pattern">
      <div className="h-1 bg-seal-gradient opacity-80" />

      <div className="px-6 py-8 max-w-lg mx-auto animate-reveal">
        {/* Language selector */}
        <div className="flex justify-end mb-8">
          <div className="bg-linen/90 backdrop-blur rounded-seal-full px-3 py-1.5 shadow-warm border border-stone/60">
            <LanguageSelector />
          </div>
        </div>

        {/* Hotel header */}
        <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-8 text-center mb-6 seal-stamp">
          {hotel!.logo_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={hotel!.logo_url} alt={hotel!.name} className="h-20 mx-auto mb-6" />
          ) : (
            <div className="seal-ring w-20 h-20 mx-auto mb-6">
              <svg className="w-10 h-10 text-brass" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 21h19.5m-18-18v18m10.5-18v18m6-13.5V21M6.75 6.75h.75m-.75 3h.75m-.75 3h.75m3-6h.75m-.75 3h.75m-.75 3h.75M6.75 21v-3.375c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21M3 3h12m-.75 4.5H21m-3.75 3.75h.008v.008h-.008v-.008zm0 3h.008v.008h-.008v-.008zm0 3h.008v.008h-.008v-.008z" />
              </svg>
            </div>
          )}
          <h1 className="text-2xl md:text-3xl font-display italic text-ink tracking-tight leading-tight">
            {t("welcome_title", { hotel: hotel!.name })}
          </h1>
          {hotel!.welcome_message && (
            <>
              <div className="divider-wax mt-5 mb-4">
                <div className="divider-wax-dot" />
              </div>
              <p className="text-ink/60 text-sm leading-relaxed font-light">{hotel!.welcome_message}</p>
            </>
          )}
        </div>

        {/* Info sections */}
        {infoItems.length > 0 && (
          <div className="space-y-2 mb-8">
            {infoItems.map((item) => (
              <div
                key={item.label}
                className="bg-linen rounded-seal px-4 py-3.5 flex items-center justify-between shadow-card border border-stone/70 card-hover"
              >
                <div className="flex items-center gap-3">
                  <div className="seal-ring w-9 h-9">
                    <span className="text-brass/70">{item.icon}</span>
                  </div>
                  <span className="text-sm text-ink/50">{item.label}</span>
                </div>
                <div className="text-sm">{item.value}</div>
              </div>
            ))}
          </div>
        )}

        {/* CTA pour QR flow */}
        <Link
          href={`/r/${params.code}/checkin`}
          className="group block w-full text-center bg-brass hover:bg-brass-dark text-linen font-medium py-4 rounded-seal transition-all duration-300 shadow-button active:scale-[0.98]"
        >
          <span className="inline-flex items-center gap-2">
            {t("welcome_start")}
            <svg className="w-4 h-4 group-hover:translate-x-0.5 transition-transform" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M13.5 4.5L21 12m0 0l-7.5 7.5M21 12H3" />
            </svg>
          </span>
        </Link>

        {/* Footer */}
        <footer className="mt-10 text-center text-xs text-ink/30">
          <Link href="/terms" target="_blank" className="hover:text-ink/60 underline underline-offset-2 transition-colors">
            {t("step_sign_terms_link")}
          </Link>
          <span className="mx-2 text-ink/20">&middot;</span>
          <Link href="/privacy" target="_blank" className="hover:text-ink/60 underline underline-offset-2 transition-colors">
            {t("step_sign_privacy_link")}
          </Link>
        </footer>
      </div>
    </main>
  );
}
