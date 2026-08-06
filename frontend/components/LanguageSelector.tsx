"use client";

import { useRouter } from "next/navigation";
import { useI18n } from "@/lib/i18n/I18nProvider";
import { LOCALES } from "@/lib/i18n/translations";

interface LanguageSelectorProps {
  /** Si vrai, le changement de langue déclenche `router.refresh()` pour que
   *  les pages rendues serveur (ex. la welcome /r/[code]) se re-rendent dans
   *  la nouvelle langue. Les pages client classiques n'en ont pas besoin. */
  refreshOnChange?: boolean;
}

export default function LanguageSelector({ refreshOnChange }: LanguageSelectorProps) {
  const { locale, setLocale } = useI18n();
  const router = useRouter();

  return (
    <select
      value={locale}
      onChange={(e) => {
        const l = e.target.value as typeof locale;
        setLocale(l);
        try {
          sessionStorage.setItem("checkmein-locale", l);
          // Cookie lisible côté serveur (SSR welcome) : path=/ + 1 an.
          document.cookie = `checkmein-locale=${l}; path=/; max-age=31536000; samesite=lax`;
        } catch {
          // sessionStorage / cookie peuvent être indisponibles (mode privé)
        }
        if (refreshOnChange) router.refresh();
      }}
      className="text-xs border border-stone-dark/30 rounded-seal-sm px-3 py-1.5 bg-linen text-ink/60 hover:border-brass/40 hover:text-ink transition-colors"
      aria-label="Language"
    >
      {LOCALES.map((l) => (
        <option key={l.value} value={l.value}>
          {l.labelNative}
        </option>
      ))}
    </select>
  );
}
