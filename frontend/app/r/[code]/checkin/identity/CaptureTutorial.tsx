"use client";

import { useI18n } from "@/lib/i18n/I18nProvider";

function IconCorners() {
  return (
    <svg aria-hidden="true" viewBox="0 0 48 48" className="w-10 h-10" fill="none" stroke="currentColor" strokeWidth={2}>
      <rect x="4" y="8" width="40" height="32" rx="3" className="text-stone-dark/40" />
      <path d="M8 18v-2a4 4 0 0 1 4-4h2" className="text-brass" strokeLinecap="round" />
      <path d="M40 18v-2a4 4 0 0 0-4-4h-2" className="text-brass" strokeLinecap="round" />
      <path d="M8 30v2a4 4 0 0 0 4 4h2" className="text-brass" strokeLinecap="round" />
      <path d="M40 30v2a4 4 0 0 1-4 4h-2" className="text-brass" strokeLinecap="round" />
      <rect x="14" y="16" width="20" height="16" rx="1.5" className="text-ink/40" />
      <circle cx="17" cy="19" r="1" className="text-brass" />
      <circle cx="31" cy="19" r="1" className="text-brass" />
      <circle cx="17" cy="29" r="1" className="text-brass" />
      <circle cx="31" cy="29" r="1" className="text-brass" />
    </svg>
  );
}

function IconFlat() {
  return (
    <svg aria-hidden="true" viewBox="0 0 48 48" className="w-10 h-10" fill="none" stroke="currentColor" strokeWidth={2}>
      <g className="text-clay/60" opacity={0.6}>
        <polygon points="18,30 28,20 36,24 26,34" />
        <line x1="22" y1="26" x2="30" y2="34" strokeLinecap="round" />
        <line x1="30" y1="26" x2="22" y2="34" strokeLinecap="round" />
      </g>
      <rect x="20" y="10" width="24" height="16" rx="1.5" className="text-verde" />
      <polyline points="24,18 27,21 32,15" className="text-linen" strokeLinecap="round" strokeLinejoin="round" fill="none" />
      <path d="M10 18 L16 18 M13 15 L13 21" className="text-ink/30" strokeLinecap="round" />
      <line x1="6" y1="44" x2="42" y2="44" className="text-stone-dark/30" />
    </svg>
  );
}

function IconLight() {
  return (
    <svg aria-hidden="true" viewBox="0 0 48 48" className="w-10 h-10" fill="none" stroke="currentColor" strokeWidth={2}>
      <g className="text-clay/60" opacity={0.6}>
        <rect x="6" y="26" width="16" height="12" rx="1.5" />
        <path d="M8 28 Q10 27 12 29 Q14 31 16 30 Q18 29 20 30" className="text-clay/40" strokeWidth={1.5} />
        <line x1="10" y1="30" x2="16" y2="36" strokeLinecap="round" />
        <line x1="16" y1="30" x2="10" y2="36" strokeLinecap="round" />
      </g>
      <rect x="26" y="10" width="16" height="12" rx="1.5" className="text-verde" />
      <rect x="28" y="12" width="12" height="3" rx="1" className="text-verde/50" opacity={0.5} />
      <rect x="28" y="16" width="12" height="3" rx="1" className="text-verde/30" opacity={0.3} />
      <path d="M34 4 L34 2 M40 6 L42 4 M42 16 L44 16 M40 26 L42 28" className="text-brass/60" strokeLinecap="round" strokeWidth={1.5} />
    </svg>
  );
}

function IconSteady() {
  return (
    <svg aria-hidden="true" viewBox="0 0 48 48" className="w-10 h-10" fill="none" stroke="currentColor" strokeWidth={2}>
      <g className="text-clay/60" opacity={0.6}>
        <rect x="4" y="24" width="16" height="14" rx="2" className="text-clay/40" strokeDasharray="2 2" />
        <line x1="10" y1="29" x2="14" y2="33" strokeLinecap="round" />
        <line x1="14" y1="29" x2="10" y2="33" strokeLinecap="round" />
      </g>
      <rect x="28" y="10" width="16" height="14" rx="2" className="text-verde" />
      <path d="M36 14 C36 14 33 18 33 22 C33 26 34 30 36 30 C38 30 40 28 40 24" className="text-linen" strokeLinecap="round" fill="none" />
      <polyline points="30,18 32,18 32,24" className="text-linen" strokeLinecap="round" />
      <polyline points="30,22 34,22" className="text-linen" strokeLinecap="round" />
    </svg>
  );
}

interface CaptureTutorialProps {
  onDismiss: () => void;
}

export default function CaptureTutorial({ onDismiss }: CaptureTutorialProps) {
  const { t } = useI18n();

  function handleDismiss() {
    try {
      sessionStorage.setItem("capture_tutorial_seen", "true");
    } catch {
      // sessionStorage may be unavailable (private browsing, SSR shim) —
      // the session flag is a nice-to-have, not a hard requirement.
    }
    onDismiss();
  }

  return (
    <div className="flex flex-col gap-5">
      <h2 className="text-lg font-display text-ink">{t("step_identity_tutorial_title")}</h2>

      <div className="flex items-center gap-4">
        <IconCorners />
        <p className="text-sm text-ink/70 flex-1">{t("step_identity_tutorial_corners")}</p>
      </div>

      <div className="flex items-center gap-4">
        <IconFlat />
        <p className="text-sm text-ink/70 flex-1">{t("step_identity_tutorial_flat")}</p>
      </div>

      <div className="flex items-center gap-4">
        <IconLight />
        <p className="text-sm text-ink/70 flex-1">{t("step_identity_tutorial_light")}</p>
      </div>

      <div className="flex items-center gap-4">
        <IconSteady />
        <p className="text-sm text-ink/70 flex-1">{t("step_identity_tutorial_steady")}</p>
      </div>

      <button
        onClick={handleDismiss}
        className="mt-2 bg-brass hover:bg-brass-dark text-linen font-medium py-3 rounded-seal transition-all"
      >
        {t("step_identity_tutorial_start")}
      </button>
    </div>
  );
}
