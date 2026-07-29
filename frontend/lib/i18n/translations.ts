import en from "./locales/en.json";
import es from "./locales/es.json";
import fr from "./locales/fr.json";
import de from "./locales/de.json";
import ar from "./locales/ar.json";

export type Locale = "en" | "es" | "fr" | "de" | "ar";

export type TranslationDict = typeof en;

const LOADED: Record<Locale, TranslationDict> = { en, es, fr, de, ar };

export const LOCALES: { value: Locale; label: string; labelNative: string }[] = [
  { value: "en", label: "English", labelNative: "English" },
  { value: "es", label: "Spanish", labelNative: "Español" },
  { value: "fr", label: "French", labelNative: "Français" },
  { value: "de", label: "German", labelNative: "Deutsch" },
  { value: "ar", label: "Arabic", labelNative: "العربية" },
];

export function detectBrowserLocale(): Locale {
  if (typeof navigator === "undefined") return "en";
  const lang = navigator.language?.slice(0, 2);
  if (lang && lang in LOADED) return lang as Locale;
  return "en";
}

export function getDict(locale: Locale): TranslationDict {
  return LOADED[locale] ?? LOADED.en;
}

export function translate(dict: TranslationDict, key: string, params?: Record<string, string>): string {
  let text = (dict as Record<string, string>)[key];
  if (text === undefined) {
    // Fallback to English
    text = (LOADED.en as Record<string, string>)[key] ?? key;
  }
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      text = text.replace(`{${k}}`, v);
    }
  }
  return text;
}
