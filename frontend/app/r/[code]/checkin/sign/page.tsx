"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useRef, useState } from "react";
import SignatureCanvas from "react-signature-canvas";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/I18nProvider";
import { StepNumbers } from "@/components/ui";

export default function SignPage({ params }: { params: { code: string } }) {
  const { t } = useI18n();
  const router = useRouter();
  const searchParams = useSearchParams();
  const checkinId = searchParams.get("checkin_id") ?? "";

  const sigRef = useRef<SignatureCanvas>(null);
  const [acceptedTerms, setAcceptedTerms] = useState(false);
  const [acceptedPrivacy, setAcceptedPrivacy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit() {
    if (!sigRef.current || sigRef.current.isEmpty()) return;
    setLoading(true);
    setError(null);
    try {
      const imageBase64 = sigRef.current.getTrimmedCanvas().toDataURL("image/png");
      await api.sign(
        checkinId,
        {
          image_base64: imageBase64,
          accepted_terms: acceptedTerms,
          accepted_privacy_policy: acceptedPrivacy,
        },
        params.code,
      );
      router.push(`/r/${params.code}/checkin/done`);
    } catch (e) {
      if (e instanceof Error && "status" in e && (e as any).status === 410) {
        setError(t("checkin_link_expired"));
      } else {
        setError(t("step_sign_error"));
      }
    } finally {
      setLoading(false);
    }
  }

  const canSubmit = acceptedTerms && acceptedPrivacy;

  return (
    <main className="min-h-screen bg-stone bg-wax-pattern">
      <div className="h-1 bg-seal-gradient opacity-80" />

      <div className="px-6 py-8 max-w-lg mx-auto animate-reveal">
        {/* Step indicator */}
        <StepNumbers current={2} total={4} className="mb-8" />

        {/* Header */}
        <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-7 text-center mb-6 seal-stamp">
          <div className="seal-ring w-16 h-16 mx-auto mb-4">
            <svg aria-hidden="true" className="w-8 h-8 text-brass" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M15.75 9V5.25A2.25 2.25 0 0013.5 3h-6a2.25 2.25 0 00-2.25 2.25v13.5A2.25 2.25 0 007.5 21h6a2.25 2.25 0 002.25-2.25V15m3 0l3-3m0 0l-3-3m3 3H9" />
            </svg>
          </div>
          <h1 className="text-2xl font-display italic text-ink tracking-tight">{t("step_sign_title")}</h1>
          <p className="text-ink/50 text-sm mt-1.5 font-light">{t("step_register_subtitle")}</p>
        </div>

        {error && (
          <div className="mb-4 flex items-center gap-2.5 text-clay-dark text-sm bg-clay-mist rounded-seal-sm px-4 py-3 border border-clay/20 animate-rise">
            <svg aria-hidden="true" className="w-5 h-5 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
            </svg>
            <span>{error}</span>
          </div>
        )}

        <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-7">
          <div className="flex flex-col gap-5">
            {/* Signature pad */}
            <div>
              <p className="text-sm font-medium text-ink/70 mb-2">{t("step_sign_title")}</p>
              <div className="border border-stone-dark/40 rounded-seal overflow-hidden bg-linen transition-all focus-within:border-brass focus-within:ring-2 focus-within:ring-brass/15">
                <SignatureCanvas
                  ref={sigRef}
                  penColor="#171410"
                  canvasProps={{ className: "w-full h-44" }}
                />
              </div>
              <button onClick={() => sigRef.current?.clear()} className="text-sm text-ink/50 mt-2 hover:text-ink flex items-center gap-1 transition-colors">
                <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M16.023 9.348h4.992v-.001M2.985 19.644v-4.992m0 0h4.992m-4.993 0l3.181 3.183a8.25 8.25 0 0013.803-3.7M4.031 9.865a8.25 8.25 0 0113.803-3.7l3.181 3.182" />
                </svg>
                {t("step_sign_clear")}
              </button>
            </div>

            {/* Checkboxes */}
            <div className="flex flex-col gap-3">
              <label className="flex items-start gap-3 text-sm cursor-pointer group">
                <input
                  type="checkbox"
                  checked={acceptedTerms}
                  onChange={(e) => setAcceptedTerms(e.target.checked)}
                  className="mt-0.5 rounded border-stone-dark/40 text-brass focus:ring-brass/30"
                />
                <span className="text-ink/60 group-hover:text-ink transition-colors">
                  {t("step_sign_terms_prefix")}{" "}
                  <a href="/terms" target="_blank" className="text-brass underline font-medium hover:text-brass-dark">
                    {t("step_sign_terms_link")}
                  </a>
                </span>
              </label>
              <label className="flex items-start gap-3 text-sm cursor-pointer group">
                <input
                  type="checkbox"
                  checked={acceptedPrivacy}
                  onChange={(e) => setAcceptedPrivacy(e.target.checked)}
                  className="mt-0.5 rounded border-stone-dark/40 text-brass focus:ring-brass/30"
                />
                <span className="text-ink/60 group-hover:text-ink transition-colors">
                  {t("step_sign_privacy_prefix")}{" "}
                  <a href="/privacy" target="_blank" className="text-brass underline font-medium hover:text-brass-dark">
                    {t("step_sign_privacy_link")}
                  </a>
                </span>
              </label>
            </div>

            <button
              onClick={handleSubmit}
              disabled={!canSubmit || loading}
              className="bg-brass hover:bg-brass-dark text-linen font-medium py-3.5 rounded-seal transition-all shadow-button active:scale-[0.98] disabled:opacity-40 disabled:transform-none disabled:shadow-none"
            >
              {loading ? (
                <span className="flex items-center justify-center gap-2">
                  <svg aria-hidden="true" className="w-4 h-4 animate-spin" fill="none" viewBox="0 0 24 24">
                    <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                    <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
                  </svg>
                  {t("step_sign_submitting")}
                </span>
              ) : (
                t("step_sign_submit")
              )}
            </button>
          </div>
        </div>
      </div>
    </main>
  );
}
