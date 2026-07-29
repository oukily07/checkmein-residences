"use client";

import { useI18n } from "@/lib/i18n/I18nProvider";
import { LOCALES } from "@/lib/i18n/translations";

export default function LanguageSelector() {
  const { locale, setLocale } = useI18n();

  return (
    <select
      value={locale}
      onChange={(e) => setLocale(e.target.value as typeof locale)}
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
