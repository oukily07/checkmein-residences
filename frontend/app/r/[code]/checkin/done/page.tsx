"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useI18n } from "@/lib/i18n/I18nProvider";
import { api, BookingPublicOut } from "@/lib/api";
import { StepNumbers } from "@/components/ui";

export default function DonePage({ params }: { params: { code: string } }) {
  const { t, locale } = useI18n();
  const [booking, setBooking] = useState<BookingPublicOut | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    // Try to resolve as booking link to show the access code
    api.resolveBookingLink(params.code, locale).then(setBooking).catch(() => {
      setError(true);
    });
  }, [params.code, locale]);

  return (
    <main className="min-h-screen bg-stone bg-wax-pattern">
      <div className="h-1 bg-seal-gradient opacity-80" />

      <div className="px-6 py-8 max-w-lg mx-auto text-center">
        {/* Step indicator */}
        <StepNumbers current={3} total={4} className="mb-8" />

        {/* Success */}
        <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-8 animate-stamp seal-stamp">
          <div className="seal-ring w-20 h-20 mx-auto mb-5">
            <svg aria-hidden="true" className="w-10 h-10 text-brass" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
          </div>
          <h1 className="text-2xl font-display italic text-ink tracking-tight">{t("step_done_title")}</h1>
          <p className="text-ink/50 text-sm mt-2 leading-relaxed font-light">{t("step_done_subtitle")}</p>
        </div>

        {/* Error fetching access code */}
        {error && (
          <div className="mt-6 bg-clay-mist rounded-seal-lg border border-clay/20 p-6 animate-rise">
            <p className="text-sm text-clay-dark font-medium">
              {t("step_done_load_error")}
            </p>
            <p className="text-xs text-clay-dark/70 mt-1">
              {t("step_done_email_sent")}
            </p>
          </div>
        )}

        {/* Access code */}
        {!error && booking?.access_code && (
          <div className="mt-6 bg-linen rounded-seal-lg shadow-elevated border border-verde/30 p-6">
            <p className="text-xs text-ink/40 font-medium uppercase tracking-wider mb-2">
              {t("access_code_label")}
            </p>
            <p className="text-3xl font-mono font-bold text-verde-dark tracking-[0.2em]">
              {booking.access_code}
            </p>
          </div>
        )}

        {/* Apartment info links */}
        <div className="mt-6 space-y-3 animate-stagger">
          {(booking?.google_maps_url || booking?.address) && (
            <a
              href={booking.google_maps_url || `https://maps.google.com/?q=${encodeURIComponent(booking.address!)}`}
              target="_blank"
              rel="noreferrer"
              className="flex items-center gap-4 px-5 py-4 rounded-seal border border-stone/70 bg-linen hover:shadow-elevated transition-all duration-200 group text-left shadow-card hover:-translate-y-0.5"
            >
              <div className="seal-ring group-hover:bg-brass/15 group-hover:border-brass/30 transition-all shrink-0">
                <svg aria-hidden="true" className="w-5 h-5 text-brass/70 group-hover:text-brass transition-colors" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M15 10.5a3 3 0 11-6 0 3 3 0 016 0z" />
                  <path strokeLinecap="round" strokeLinejoin="round" d="M19.5 10.5c0 7.142-7.5 11.25-7.5 11.25S4.5 17.642 4.5 10.5a7.5 7.5 0 1115 0z" />
                </svg>
              </div>
              <span className="font-medium text-ink/70 group-hover:text-ink transition-colors">
                {t("view_on_google_maps")}
              </span>
              <svg aria-hidden="true" className="w-5 h-5 ml-auto text-stone-dark/40 group-hover:text-brass transition-colors" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M8.25 4.5l7.5 7.5-7.5 7.5" />
              </svg>
            </a>
          )}

          {/* Liens d'info appartement */}
          {booking?.wifi_name && (
            <div className="flex items-center gap-4 px-5 py-4 rounded-seal border border-stone/70 bg-linen shadow-card">
              <div className="seal-ring shrink-0">
                <svg aria-hidden="true" className="w-5 h-5 text-brass/70" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M8.288 15.038a5.25 5.25 0 017.424 0M5.106 11.856c3.807-3.808 9.98-3.808 13.788 0M1.924 8.674c5.565-5.565 14.587-5.565 20.152 0M12.53 18.22l-.53.53-.53-.53a.75.75 0 011.06 0z" />
                </svg>
              </div>
              <div className="flex-1 text-left">
                <p className="text-xs text-ink/40">{t("wifi")}</p>
                <p className="font-mono text-sm text-ink font-medium">{booking.wifi_name}</p>
                {booking.wifi_password && (
                  <p className="font-mono text-xs text-ink/40">{t("password_label", { password: booking.wifi_password })}</p>
                )}
              </div>
            </div>
          )}

          {booking?.house_rules && (
            <div className="flex items-center gap-4 px-5 py-4 rounded-seal border border-stone/70 bg-linen shadow-card">
              <div className="seal-ring shrink-0">
                <svg aria-hidden="true" className="w-5 h-5 text-brass/70" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75m-3-7.036A11.959 11.959 0 013.598 6 11.99 11.99 0 003 9.749c0 5.592 3.824 10.29 9 11.623 5.176-1.332 9-6.03 9-11.622 0-1.31-.21-2.571-.598-3.751h-.152c-3.196 0-6.1-1.248-8.25-3.285z" />
                </svg>
              </div>
              <div className="flex-1 text-left">
                <p className="text-xs text-ink/40">{t("house_rules")}</p>
                <p className="text-sm text-ink">{booking.house_rules}</p>
              </div>
            </div>
          )}

          {/* Retour aux infos */}
          <Link
            href={`/r/${params.code}`}
            className="flex items-center gap-4 px-5 py-4 rounded-seal border border-stone/70 bg-linen hover:shadow-elevated transition-all duration-200 group text-left shadow-card hover:-translate-y-0.5"
          >
            <div className="seal-ring group-hover:bg-brass/15 group-hover:border-brass/30 transition-all shrink-0">
              <svg aria-hidden="true" className="w-5 h-5 text-brass/70 group-hover:text-brass transition-colors" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 21h19.5m-18-18v18m10.5-18v18m6-13.5V21M6.75 6.75h.75m-.75 3h.75m-.75 3h.75m3-6h.75m-.75 3h.75m-.75 3h.75M6.75 21v-3.375c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21" />
              </svg>
            </div>
            <span className="font-medium text-ink/70 group-hover:text-ink transition-colors">
              {t("view_apartment_info")}
            </span>
            <svg aria-hidden="true" className="w-5 h-5 ml-auto text-stone-dark/40 group-hover:text-brass transition-colors" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M8.25 4.5l7.5 7.5-7.5 7.5" />
            </svg>
          </Link>
        </div>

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
