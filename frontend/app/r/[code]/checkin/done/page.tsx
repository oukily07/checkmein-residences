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
    api.resolveBookingLink(params.code, locale).then(setBooking).catch(() => {
      setError(true);
    });
  }, [params.code, locale]);

  return (
    <main className="min-h-screen bg-stone/10 flex flex-col items-center">
      <div className="w-full h-px bg-stone/50" />

      <div className="w-full max-w-lg px-6 py-16 flex flex-col items-center">
        {/* Step indicator */}
        <StepNumbers current={3} total={4} className="mb-12" />

        {/* Success Header */}
        <div className="bg-white border border-stone/50 rounded-lg p-10 w-full text-center animate-reveal">
          <div className="w-10 h-10 mx-auto rounded-full border border-verde/30 bg-verde/5 flex items-center justify-center mb-6">
            <svg aria-hidden="true" className="w-5 h-5 text-verde" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
          </div>
          <h1 className="font-display italic text-3xl text-ink tracking-tight">
            {t("step_done_title")}
          </h1>
          <p className="text-sm text-ink/40 mt-2 leading-relaxed">
            {t("step_done_subtitle")}
          </p>
        </div>

        {/* Error fetching access code */}
        {error && (
          <div className="mt-8 w-full bg-clay-mist/10 border border-clay/20 rounded-md p-6 animate-rise">
            <div className="flex items-center gap-2 mb-2">
              <span className="w-1.5 h-1.5 rounded-full bg-clay"></span>
              <p className="text-xs font-medium text-clay-dark uppercase tracking-wider">
                {t("step_done_load_error")}
              </p>
            </div>
            <p className="text-sm text-clay-dark/70 pl-3.5">
              {t("step_done_email_sent")}
            </p>
          </div>
        )}

        {/* Access code */}
        {!error && booking?.access_code && (
          <div className="mt-8 w-full bg-white border border-stone/50 rounded-lg p-8 text-center animate-reveal">
            <p className="text-[11px] text-ink/40 font-medium uppercase tracking-[0.2em] mb-3">
              {t("access_code_label")}
            </p>
            <p className="text-4xl font-mono font-light text-ink tracking-[0.3em]">
              {booking.access_code}
            </p>
          </div>
        )}

        {/* Apartment info links */}
        <div className="mt-8 w-full space-y-3">
          {(booking?.google_maps_url || booking?.address) && (
            <a
              href={booking.google_maps_url || `https://maps.google.com/?q=${encodeURIComponent(booking.address!)}`}
              target="_blank"
              rel="noreferrer"
              className="flex items-center gap-4 px-5 py-4 rounded-md border border-stone/50 bg-white hover:bg-stone/5 transition-colors duration-300 group text-left active:translate-y-px"
            >
              <div className="w-10 h-10 rounded-md border border-stone/50 flex items-center justify-center shrink-0 group-hover:border-brass/30 transition-colors duration-300">
                <svg aria-hidden="true" className="w-5 h-5 text-ink/40 group-hover:text-brass transition-colors duration-300" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M15 10.5a3 3 0 11-6 0 3 3 0 016 0z" />
                  <path strokeLinecap="round" strokeLinejoin="round" d="M19.5 10.5c0 7.142-7.5 11.25-7.5 11.25S4.5 17.642 4.5 10.5a7.5 7.5 0 1115 0z" />
                </svg>
              </div>
              <span className="text-sm font-medium text-ink/70 group-hover:text-ink transition-colors duration-300">
                {t("view_on_google_maps")}
              </span>
              <svg aria-hidden="true" className="w-5 h-5 ml-auto text-ink/30 group-hover:text-brass group-hover:translate-x-0.5 transition-all duration-300" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M8.25 4.5l7.5 7.5-7.5 7.5" />
              </svg>
            </a>
          )}

          {/* Liens d'info appartement */}
          {booking?.wifi_name && (
            <div className="flex items-center gap-4 px-5 py-4 rounded-md border border-stone/50 bg-white">
              <div className="w-10 h-10 rounded-md border border-stone/50 flex items-center justify-center shrink-0">
                <svg aria-hidden="true" className="w-5 h-5 text-ink/40" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M8.288 15.038a5.25 5.25 0 017.424 0M5.106 11.856c3.807-3.808 9.98-3.808 13.788 0M1.924 8.674c5.565-5.565 14.587-5.565 20.152 0M12.53 18.22l-.53.53-.53-.53a.75.75 0 011.06 0z" />
                </svg>
              </div>
              <div className="flex-1 text-left">
                <p className="text-[10px] text-ink/40 uppercase tracking-wider">{t("wifi")}</p>
                <p className="font-mono text-sm text-ink font-medium mt-0.5">{booking.wifi_name}</p>
                {booking.wifi_password && (
                  <p className="font-mono text-xs text-ink/40 mt-0.5">{t("password_label", { password: booking.wifi_password })}</p>
                )}
              </div>
            </div>
          )}

          {booking?.house_rules && (
            <div className="flex items-center gap-4 px-5 py-4 rounded-md border border-stone/50 bg-white">
              <div className="w-10 h-10 rounded-md border border-stone/50 flex items-center justify-center shrink-0">
                <svg aria-hidden="true" className="w-5 h-5 text-ink/40" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75m-3-7.036A11.959 11.959 0 013.598 6 11.99 11.99 0 003 9.749c0 5.592 3.824 10.29 9 11.623 5.176-1.332 9-6.03 9-11.622 0-1.31-.21-2.571-.598-3.751h-.152c-3.196 0-6.1-1.248-8.25-3.285z" />
                </svg>
              </div>
              <div className="flex-1 text-left">
                <p className="text-[10px] text-ink/40 uppercase tracking-wider">{t("house_rules")}</p>
                <p className="text-sm text-ink mt-0.5">{booking.house_rules}</p>
              </div>
            </div>
          )}

          {/* Retour aux infos */}
          <Link
            href={`/r/${params.code}`}
            className="flex items-center gap-4 px-5 py-4 rounded-md border border-stone/50 bg-white hover:bg-stone/5 transition-colors duration-300 group text-left active:translate-y-px"
          >
            <div className="w-10 h-10 rounded-md border border-stone/50 flex items-center justify-center shrink-0 group-hover:border-brass/30 transition-colors duration-300">
              <svg aria-hidden="true" className="w-5 h-5 text-ink/40 group-hover:text-brass transition-colors duration-300" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 21h19.5m-18-18v18m10.5-18v18m6-13.5V21M6.75 6.75h.75m-.75 3h.75m-.75 3h.75m3-6h.75m-.75 3h.75m-.75 3h.75M6.75 21v-3.375c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21" />
              </svg>
            </div>
            <span className="text-sm font-medium text-ink/70 group-hover:text-ink transition-colors duration-300">
              {t("view_apartment_info")}
            </span>
            <svg aria-hidden="true" className="w-5 h-5 ml-auto text-ink/30 group-hover:text-brass group-hover:translate-x-0.5 transition-all duration-300" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M8.25 4.5l7.5 7.5-7.5 7.5" />
            </svg>
          </Link>
        </div>

        {/* Footer */}
        <footer className="mt-16 text-center text-xs text-ink/30">
          <Link href="/terms" target="_blank" className="hover:text-ink/60 transition-colors duration-300 underline underline-offset-2">
            {t("step_sign_terms_link")}
          </Link>
          <span className="mx-2 text-ink/20">&middot;</span>
          <Link href="/privacy" target="_blank" className="hover:text-ink/60 transition-colors duration-300 underline underline-offset-2">
            {t("step_sign_privacy_link")}
          </Link>
        </footer>
      </div>
    </main>
  );
}