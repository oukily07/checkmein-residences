"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import type { Locale, TranslationDict } from "./translations";
import { detectBrowserLocale, getDict, translate } from "./translations";

interface I18nContextValue {
  locale: Locale;
  setLocale: (l: Locale) => void;
  dict: TranslationDict;
  t: (key: string, params?: Record<string, string | number>) => string;
}

const I18nContext = createContext<I18nContextValue | null>(null);

/** Get locale synchronously — returns "en" on server, checks sessionStorage on client. */
function getInitialLocale(): Locale {
  if (typeof window === "undefined") return "en";
  try {
    const stored = sessionStorage.getItem("checkmein-locale");
    if (stored && ["en", "es", "fr", "de", "ar"].includes(stored)) return stored as Locale;
  } catch {
    // sessionStorage may be unavailable
  }
  return detectBrowserLocale();
}

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(getInitialLocale());
  const [dict, setDict] = useState<TranslationDict>(getDict(locale));

  // On mount, sync with sessionStorage (no SSR mismatch since initial matches)
  useEffect(() => {
    const stored = getInitialLocale();
    if (stored !== locale) {
      setLocaleState(stored);
      setDict(getDict(stored));
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const setLocale = useCallback((l: Locale) => {
    setLocaleState(l);
    setDict(getDict(l));
    try {
      sessionStorage.setItem("checkmein-locale", l);
    } catch {
      // sessionStorage may be unavailable
    }
  }, []);

  const t = useCallback(
    (key: string, params?: Record<string, string | number>) =>
      translate(dict, key, params as Record<string, string> | undefined),
    [dict]
  );

  return (
    <I18nContext.Provider value={{ locale, setLocale, dict, t }}>
      {children}
    </I18nContext.Provider>
  );
}

export function useI18n(): I18nContextValue {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n must be used inside I18nProvider");
  return ctx;
}
