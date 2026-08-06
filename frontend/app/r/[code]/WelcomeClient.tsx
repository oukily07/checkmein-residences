"use client";

import { useEffect } from "react";
import LanguageSelector from "@/components/LanguageSelector";
import { useI18n } from "@/lib/i18n/I18nProvider";
import type { Locale } from "@/lib/i18n/translations";

/**
 * Îlot client de la page welcome (rendu serveur).
 *
 * Deux rôles :
 * 1. Synchronise le provider i18n (sessionStorage) avec la locale SSR
 *    (cookie / Accept-Language) pour que le sélecteur affiche la bonne langue.
 * 2. Rend le sélecteur de langue avec `refreshOnChange` : au changement, le
 *    cookie est écrit et `router.refresh()` re-rend la page côté serveur dans
 *    la nouvelle langue (la page welcome est un server component).
 */
export default function WelcomeClient({ locale }: { locale: Locale }) {
  const { setLocale } = useI18n();

  useEffect(() => {
    setLocale(locale);
  }, [locale, setLocale]);

  return <LanguageSelector refreshOnChange />;
}
