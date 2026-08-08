"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, OcrResult, VerifyFieldResult } from "@/lib/api";
import { useI18n } from "@/lib/i18n/I18nProvider";
import { StepNumbers } from "@/components/ui";
import CaptureTutorial from "./CaptureTutorial";
import LiveCapture from "./LiveCapture";

const ALL_FIELDS = ["first_name", "last_name", "date_of_birth", "nationality", "gender", "document_number", "expiration_date"] as const;

// Which fields are relevant for checksum-error highlighting on medium confidence
function _fieldsFromChecksumErrors(errors: string[]): Set<string> {
  const map: Record<string, string> = {
    "TD1 expiry check digit": "expiration_date",
    "TD3 expiry check digit": "expiration_date",
    "TD1 DOB check digit": "date_of_birth",
    "TD3 DOB check digit": "date_of_birth",
    "TD1 document number check digit": "document_number",
    "TD3 document number check digit": "document_number",
    "TD1 composite check digit": "expiration_date",
    "TD3 composite check digit": "expiration_date",
  };
  const result = new Set<string>();
  for (const err of errors) {
    for (const [prefix, field] of Object.entries(map)) {
      if (err.startsWith(prefix)) {
        result.add(field);
      }
    }
  }
  return result;
}

export default function IdentityPage({ params }: { params: { code: string } }) {
  const { t } = useI18n();
  const router = useRouter();
  const searchParams = useSearchParams();
  const checkinId = searchParams.get("checkin_id") ?? "";
  const requiresSignature = searchParams.get("requires_signature") === "true";

  const [docType, setDocType] = useState<"passport" | "national_id">("passport");
  const [file, setFile] = useState<File | null>(null);

  // Phase RECTO/VERSO :
  //   "select"        → choix du type de document + premier upload
  //   "capture_back"  → capture du verso (national_id uniquement)
  //   "confirm"       → vérification des champs OCR
  type CapturePhase = "select" | "capture_back" | "confirm";
  const [phase, setPhase] = useState<CapturePhase>("select");

  // Résultat OCR pour chaque face
  const [frontResult, setFrontResult] = useState<OcrResult | null>(null);
  const [backResult, setBackResult] = useState<OcrResult | null>(null);

  // The full merged OCR result (includes confidence, mrz_checksum_errors, etc.)
  const [extracted, setExtracted] = useState<OcrResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Échec EXPLICITE de l'OCR serveur (modèle absent / téléchargement /
  // inférence) — distingué de « champ vide » (low confidence). Bannière
  // persistante : le guest comprend POURQUOI rien n'a été extrait, et sait
  // qu'il peut saisir manuellement. Effacée uniquement au retake.
  const [ocrError, setOcrError] = useState<string | null>(null);
  const [mismatchFields, setMismatchFields] = useState<Record<string, boolean> | null>(null);
  const [suggestions, setSuggestions] = useState<Record<string, string | null>>({});
  const [correctedFields, setCorrectedFields] = useState<Set<string>>(new Set());

  // Debounce timer for verify-field calls
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Track the ORIGINAL OCR values separately so we can pass them to verify-field
  // even when the visible form shows empty inputs (low confidence).
  const ocrValuesRef = useRef<Record<string, string | null>>({});

  const [cameraPhase, setCameraPhase] = useState<"idle" | "tutorial" | "live">("idle");
  const [tutorialSeen, setTutorialSeen] = useState(false);

  // Derived confidence state
  const confidence = extracted?.confidence ?? "low";
  const isLowConfidence = confidence === "low";
  const isMediumConfidence = confidence === "medium";
  const isHighConfidence = confidence === "high";
  const checksumFields = extracted ? _fieldsFromChecksumErrors(extracted.mrz_checksum_errors ?? []) : new Set<string>();

  useEffect(() => {
    try {
      if (sessionStorage.getItem("capture_tutorial_seen") === "true") {
        setTutorialSeen(true);
      }
    } catch {
      // sessionStorage unavailable
    }
  }, []);

  function handleStartCamera() {
    if (tutorialSeen) {
      setCameraPhase("live");
    } else {
      setCameraPhase("tutorial");
    }
  }

  function handleTutorialDismiss() {
    setTutorialSeen(true);
    setCameraPhase("live");
  }

  const FIELD_LABELS: Record<string, string> = {
    first_name: t("field_first_name"),
    last_name: t("field_last_name"),
    date_of_birth: t("field_date_of_birth"),
    nationality: t("field_nationality"),
    gender: t("field_gender"),
    document_number: t("field_document_number"),
    expiration_date: t("field_expiration_date"),
  };

  // Traduit le code d'erreur OCR renvoyé par le backend en raison lisible
  // pour le guest. Repli : message serveur brut, puis message générique.
  function ocrErrorReason(code: string | null | undefined, fallback: string | null | undefined): string {
    const map: Record<string, string> = {
      model_unavailable: t("ocr_error_model_unavailable"),
      model_download_failed: t("ocr_error_model_download_failed"),
      model_load_failed: t("ocr_error_model_load_failed"),
      inference_failed: t("ocr_error_inference_failed"),
    };
    return (code && map[code]) ?? fallback ?? t("ocr_error_inference_failed");
  }

  async function handleUpload(capturedFile?: File, quality?: { laplacianVariance?: number; sharpness?: string; brightness?: string } | null, uploadSide?: string) {
    const fileToUpload = capturedFile ?? file;
    if (!fileToUpload) return;
    setLoading(true);
    setError(null);

    const side = uploadSide ?? (phase === "capture_back" ? "back" : "front");

    // Stocker les OCR values pour verify-field même avant la confirmation
    // (utile pendant la capture back où on vérifie les champs du recto)
    if (frontResult && side === "back") {
      const merged = mergeOcrResults(frontResult, { first_name: null, last_name: null, date_of_birth: null, nationality: null, gender: null, document_number: null, expiration_date: null, raw_text: "", glare_detected: false, mrz_source: false, mrz_found: false, mrz_valid: null, mrz_checksum_errors: [], confidence: "low" });
      ocrValuesRef.current = {
        first_name: merged.first_name,
        last_name: merged.last_name,
        date_of_birth: merged.date_of_birth,
        nationality: merged.nationality,
        gender: merged.gender,
        document_number: merged.document_number,
        expiration_date: merged.expiration_date,
      };
    }

    try {
      const result = await api.uploadIdentity(checkinId, docType, fileToUpload, quality ?? undefined, side, params.code) as OcrResult;

      if (result.ocr_ok === false) {
        // OCR serveur en échec EXPLICITE (pas juste « aucun champ lu »).
        // Bannière persistante qui explique pourquoi — l'écran suivant reste
        // accessible (saisie manuelle possible).
        setOcrError(t("step_identity_ocr_failed", { reason: ocrErrorReason(result.ocr_error_code, result.ocr_error) }));
      } else {
        // Analyse lancée et terminée (même si aucun champ extrait → low
        // confidence, l'écran de confirmation le gère déjà).
        setOcrError(null);
      }

      if (side === "back") {
        // Stocker le résultat verso
        setBackResult(result);
        // Fusionner front + back pour la confirmation
        const merged = mergeOcrResults(frontResult, result);
        setExtracted(merged);
        setPhase("confirm");
      } else {
        // Stocker le résultat recto
        setFrontResult(result);

        if (docType === "national_id") {
          // Passer à la capture du verso
          setPhase("capture_back");
          setLoading(false);
          return;
        }
        // Pour passport : confirmation directe
        setExtracted(result);
        setPhase("confirm");
      }
    } catch (e) {
      if (e instanceof Error && "status" in e && (e as any).status === 410) {
        setError(t("checkin_link_expired"));
      } else if (e instanceof Error && "status" in e && (e as any).status === 413) {
        setError(t("step_identity_file_too_large"));
      } else if (e instanceof Error && "status" in e && (e as any).status === 408) {
        // Timeout client (120 s) : le serveur n'a pas répondu à temps — on
        // l'explique au lieu du spinner infini d'avant (« aucun output »).
        setError(t("step_identity_ocr_timeout"));
      } else if (e instanceof Error && "status" in e && (e as any).status === 502) {
        // L'analyse a réussi mais l'image n'a pas pu être enregistrée
        // (stockage Supabase indisponible) — erreur infra, pas du client.
        setError(t("step_identity_storage_error"));
      } else {
        setError(t("step_identity_upload_error"));
      }
    } finally {
      setLoading(false);
    }
  }

  /** Fusionne les résultats OCR du recto et du verso.
   *  Le verso (MRZ) est prioritaire pour les champs techniques,
   *  le recto pour les noms. */
  function mergeOcrResults(front: OcrResult | null, back: OcrResult | null): OcrResult {
    const merged: OcrResult = {
      first_name: null,
      last_name: null,
      date_of_birth: null,
      nationality: null,
      gender: null,
      document_number: null,
      expiration_date: null,
      raw_text: (front?.raw_text ?? "") + "\n" + (back?.raw_text ?? ""),
      glare_detected: (front?.glare_detected ?? false) || (back?.glare_detected ?? false),
      mrz_source: back?.mrz_source ?? front?.mrz_source ?? false,
      mrz_found: back?.mrz_found ?? front?.mrz_found ?? false,
      mrz_valid: back?.mrz_valid ?? front?.mrz_valid ?? null,
      mrz_checksum_errors: back?.mrz_checksum_errors ?? front?.mrz_checksum_errors ?? [],
      confidence: back?.confidence === "high" ? "high" : front?.confidence ?? "low",
    };

    // Le recto apporte les noms
    if (front) {
      merged.first_name = front.first_name;
      merged.last_name = front.last_name;
    }

    // Le verso (MRZ) écrase les champs techniques
    if (back) {
      merged.document_number = back.document_number ?? front?.document_number ?? null;
      merged.expiration_date = back.expiration_date ?? front?.expiration_date ?? null;
      merged.nationality = back.nationality ?? front?.nationality ?? null;
      merged.date_of_birth = back.date_of_birth ?? front?.date_of_birth ?? null;
      merged.gender = back.gender ?? front?.gender ?? null;
    }

    // Le recto comble les trous laissés par le verso
    if (front) {
      merged.date_of_birth = merged.date_of_birth ?? front.date_of_birth;
      merged.nationality = merged.nationality ?? front.nationality;
      merged.gender = merged.gender ?? front.gender;
      merged.document_number = merged.document_number ?? front.document_number;
      merged.expiration_date = merged.expiration_date ?? front.expiration_date;
    }

    return merged;
  }

  async function handleRetakeBackCapture(capturedFile?: File, quality?: { laplacianVariance?: number; sharpness?: string; brightness?: string } | null) {
    setError(null);
    // Pour le verso, on upload directement
    await handleUpload(capturedFile, quality, "back");
  }

  // Debounced Levenshtein verification — used for low confidence
  const debouncedVerifyField = useCallback(
    (field: string, userInput: string) => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
      const ocrVal = ocrValuesRef.current[field];
      if (!ocrVal || !userInput) {
        setSuggestions((prev) => ({ ...prev, [field]: null }));
        return;
      }
      debounceRef.current = setTimeout(async () => {
        try {
          const result: VerifyFieldResult = await api.verifyField(checkinId, {
            field,
            user_input: userInput,
            ocr_value: ocrVal,
          });
          setSuggestions((prev) => ({ ...prev, [field]: result.suggestion ?? null }));
          if (result.match) {
            setCorrectedFields((prev) => new Set(prev).add(field));
          }
        } catch {
          // silently ignore — verify-field is non-blocking
        }
      }, 300);
    },
    [checkinId],
  );

  useEffect(() => {
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, []);

  function handleFieldChange(field: string, value: string) {
    if (!extracted) return;
    setExtracted({ ...extracted, [field]: value || null });
    if (mismatchFields) {
      const next = { ...mismatchFields };
      delete next[field];
      setMismatchFields(Object.keys(next).length > 0 ? next : null);
    }
    // Clear suggestion for this field as user types
    setSuggestions((prev) => ({ ...prev, [field]: null }));
    // Debounced Levenshtein check (active for all confidence levels)
    debouncedVerifyField(field, value);
  }

  function handleApplySuggestion(field: string, suggestion: string) {
    if (!extracted) return;
    setExtracted({ ...extracted, [field]: suggestion });
    setSuggestions((prev) => ({ ...prev, [field]: null }));
    setCorrectedFields((prev) => new Set(prev).add(field));
  }

  function _redirectAfterConfirm() {
    const base = `/r/${params.code}/checkin`;
    if (requiresSignature) {
      return `${base}/sign?checkin_id=${checkinId}`;
    }
    return `${base}/done`;
  }

  async function handleConfirm() {
    if (!extracted) return;
    setLoading(true);
    setError(null);
    try {
      const result = await api.confirmIdentity(
        checkinId,
        {
          first_name: extracted.first_name ?? "",
          last_name: extracted.last_name ?? "",
          date_of_birth: extracted.date_of_birth ?? undefined,
          nationality: extracted.nationality ?? undefined,
          gender: extracted.gender ?? undefined,
          document_number: extracted.document_number ?? undefined,
          expiration_date: extracted.expiration_date ?? undefined,
        },
        params.code,
      );
      if (result.has_mismatch) {
        setMismatchFields(result.mismatch_fields);
        setLoading(false);
        return;
      }
      router.push(_redirectAfterConfirm());
    } catch (e) {
      if (e instanceof Error && "status" in e && (e as any).status === 410) {
        setError(t("checkin_link_expired"));
      } else if (e instanceof Error && "status" in e && (e as any).status === 409) {
        setError(t("step_identity_name_mismatch"));
      } else {
        setError(t("step_identity_confirm_error"));
      }
    } finally {
      setLoading(false);
    }
  }

  function handleContinueAnyway() {
    router.push(_redirectAfterConfirm());
  }

  function handleRetake() {
    setExtracted(null);
    setFile(null);
    setMismatchFields(null);
    setSuggestions({});
    setCorrectedFields(new Set());
    setError(null);
    setOcrError(null);
    setFrontResult(null);
    setBackResult(null);
    setPhase("select");
  }

  function handleCameraCapture(capturedFile: File, quality?: { laplacianVariance?: number; sharpness?: string; brightness?: string } | null) {
    setFile(capturedFile);
    setCameraPhase("idle");
    const uploadSide = phase === "capture_back" ? "back" : undefined;
    handleUpload(capturedFile, quality, uploadSide);
  }

  return (
    <main className="min-h-screen bg-stone bg-wax-pattern">
      <div className="h-1 bg-seal-gradient opacity-80" />

      <div className="px-6 py-8 max-w-lg mx-auto animate-reveal">
        {/* Step indicator */}
        <StepNumbers current={1} total={4} className="mb-8" />

        {/* Header */}
        <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-7 text-center mb-6 seal-stamp">
          <div className="seal-ring w-16 h-16 mx-auto mb-4">
            <svg aria-hidden="true" className="w-8 h-8 text-brass" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M15.75 6a3.75 3.75 0 11-7.5 0 3.75 3.75 0 017.5 0zM4.501 20.118a7.5 7.5 0 0114.998 0A17.933 17.933 0 0112 21.75c-2.676 0-5.216-.584-7.499-1.632z" />
            </svg>
          </div>
          <h1 className="text-2xl font-display italic text-ink tracking-tight">{t("step_identity_title")}</h1>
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

        {/* Échec EXPLICITE de l'analyse OCR — persistant sur toutes les phases
            (le guest doit savoir POURQUOI les champs peuvent être vides). */}
        {ocrError && (
          <div className="mb-4 flex items-start gap-2.5 text-brass-dark text-sm bg-brass/5 rounded-seal-sm px-4 py-3 border border-brass/30 animate-rise">
            <svg aria-hidden="true" className="w-5 h-5 shrink-0 mt-0.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M11.25 11.25l.041-.02a.75.75 0 011.063.852l-.708 2.836a.75.75 0 001.063.853l.041-.021M21 12a9 9 0 11-18 0 9 9 0 0118 0zm-9-3.75h.008v.008H12V8.25z" />
            </svg>
            <span>{ocrError}</span>
          </div>
        )}

        {/* Phase RECTO/VERSO : capture du recto ou passport */}
        {phase === "select" && (
          <>
            {cameraPhase === "live" && (
              <LiveCapture
                documentType={docType}
                onCapture={handleCameraCapture}
                onFallback={() => setCameraPhase("idle")}
              />
            )}

            {cameraPhase === "idle" && (
              <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-7">
                <div className="flex flex-col gap-5">
                  {/* Camera entry button */}
                  <button
                    onClick={handleStartCamera}
                    className="bg-brass hover:bg-brass-dark text-linen font-medium py-4 rounded-seal transition-all shadow-button active:scale-[0.98] flex items-center justify-center gap-2"
                  >
                    <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                      <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z" />
                      <circle cx="12" cy="13" r="4" />
                    </svg>
                    {t("step_identity_camera_start")}
                  </button>

                  <div className="relative">
                    <div className="absolute inset-0 flex items-center">
                      <div className="w-full border-t border-stone-dark/30" />
                    </div>
                    <div className="relative flex justify-center text-xs text-ink/40">
                      <span className="bg-linen px-2">{t("step_identity_camera_upload")}</span>
                    </div>
                  </div>

                  <div className="flex gap-2">
                    {(["passport", "national_id"] as const).map((tKey) => (
                      <button
                        key={tKey}
                        onClick={() => setDocType(tKey)}
                        className={`flex-1 py-2.5 rounded-seal-sm border text-sm font-medium transition-all ${
                          docType === tKey ? "bg-brass text-linen border-brass shadow-sm" : "border-stone-dark/40 text-ink/60 hover:border-brass/50"
                        }`}
                      >
                        {tKey === "passport" ? t("step_identity_passport") : t("step_identity_national_id")}
                      </button>
                    ))}
                  </div>

                  {/* Document alignment guide */}
                  <div className="relative flex items-center justify-center">
                    <div
                      className="w-full border-2 border-dashed border-brass/30 rounded-seal bg-brass/[0.02] flex flex-col items-center justify-center gap-2 py-8"
                      style={{ aspectRatio: docType === "passport" ? "1.42 / 1" : "1.59 / 1" }}
                    >
                      <span className="absolute top-0 left-0 w-5 h-5 border-t-2 border-l-2 border-brass/40 rounded-tl" />
                      <span className="absolute top-0 right-0 w-5 h-5 border-t-2 border-r-2 border-brass/40 rounded-tr" />
                      <span className="absolute bottom-0 left-0 w-5 h-5 border-b-2 border-l-2 border-brass/40 rounded-bl" />
                      <span className="absolute bottom-0 right-0 w-5 h-5 border-b-2 border-r-2 border-brass/40 rounded-br" />
                      <svg aria-hidden="true" className="w-7 h-7 text-ink/30" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                        <rect x="3" y="4" width="18" height="16" rx="2" stroke="currentColor" fill="none" />
                        <line x1="8" y1="9" x2="16" y2="9" stroke="currentColor" strokeLinecap="round" />
                        <line x1="8" y1="13" x2="12" y2="13" stroke="currentColor" strokeLinecap="round" />
                      </svg>
                      <span className="text-xs text-ink/40 text-center px-2">{t("step_identity_align_hint")}</span>
                    </div>
                  </div>

                  {/* Photo tips card */}
                  <div className="rounded-seal-sm border border-brass/15 bg-brass/5 px-4 py-3 text-sm">
                    <p className="font-medium text-brass-dark mb-1.5 flex items-center gap-1.5">
                      <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                        <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z" />
                      </svg>
                      {t("step_identity_photo_tips_title")}
                    </p>
                    <ul className="list-disc list-inside space-y-1 text-brass-dark/70 text-xs">
                      <li>{t("step_identity_tip_flat")}</li>
                      <li>{t("step_identity_tip_light")}</li>
                      <li>{t("step_identity_tip_corners")}</li>
                    </ul>
                  </div>

                  <input
                    type="file"
                    accept="image/*"
                    capture="environment"
                    onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                    className="border border-dashed border-stone-dark/40 rounded-seal-sm px-4 py-3 bg-linen text-sm text-ink/50 file:mr-3 file:py-1.5 file:px-3 file:rounded-seal-sm file:border-0 file:bg-brass/10 file:text-brass-dark file:text-sm file:font-medium hover:file:bg-brass/20 transition-all"
                  />

                  <button
                    onClick={() => handleUpload()}
                    disabled={!file || loading}
                    className="bg-brass hover:bg-brass-dark text-linen font-medium py-3.5 rounded-seal transition-all shadow-button active:scale-[0.98] disabled:opacity-40 disabled:transform-none disabled:shadow-none"
                  >
                    {loading ? (
                      <span className="flex items-center justify-center gap-2">
                        <svg aria-hidden="true" className="w-4 h-4 animate-spin" fill="none" viewBox="0 0 24 24">
                          <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                          <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
                        </svg>
                        {t("step_identity_scanning")}
                      </span>
                    ) : (
                      t("step_identity_scan")
                    )}
                  </button>
                </div>
              </div>
            )}

            {cameraPhase === "tutorial" && (
              <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-7 animate-reveal">
                <CaptureTutorial onDismiss={handleTutorialDismiss} />
                <button
                  onClick={() => setCameraPhase("idle")}
                  className="mt-4 text-sm text-ink/50 hover:text-ink underline underline-offset-2 transition-colors"
                >
                  ← {t("step_identity_camera_upload")}
                </button>
              </div>
            )}
          </>
        )}

        {/* Phase RECTO/VERSO : capture du verso (après le recto) */}
        {phase === "capture_back" && (
          <>
            {cameraPhase === "live" && (
              <LiveCapture
                documentType={docType}
                onCapture={handleCameraCapture}
                onFallback={() => setCameraPhase("idle")}
              />
            )}

            {cameraPhase === "idle" && (
              <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-7 animate-reveal">
                <div className="flex flex-col gap-5">
                  <div className="bg-brass/5 rounded-seal-sm border border-brass/20 px-4 py-3 text-center">
                    <p className="text-sm font-medium text-brass-dark mb-1">
                      {t("step_identity_back_capture_title")}
                    </p>
                    <p className="text-xs text-brass-dark/70">
                      {t("step_identity_back_capture_hint")}
                    </p>
                  </div>

                  {/* Camera entry button */}
                  <button
                    onClick={handleStartCamera}
                    className="bg-brass hover:bg-brass-dark text-linen font-medium py-4 rounded-seal transition-all shadow-button active:scale-[0.98] flex items-center justify-center gap-2"
                  >
                    <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                      <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z" />
                      <circle cx="12" cy="13" r="4" />
                    </svg>
                    {t("step_identity_scan_back")}
                  </button>

                  <input
                    type="file"
                    accept="image/*"
                    capture="environment"
                    onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                    className="border border-dashed border-stone-dark/40 rounded-seal-sm px-4 py-3 bg-linen text-sm text-ink/50 file:mr-3 file:py-1.5 file:px-3 file:rounded-seal-sm file:border-0 file:bg-brass/10 file:text-brass-dark file:text-sm file:font-medium hover:file:bg-brass/20 transition-all"
                  />

                  <button
                    onClick={() => handleUpload()}
                    disabled={!file || loading}
                    className="bg-brass hover:bg-brass-dark text-linen font-medium py-3.5 rounded-seal transition-all shadow-button active:scale-[0.98] disabled:opacity-40 disabled:transform-none disabled:shadow-none"
                  >
                    {loading ? (
                      <span className="flex items-center justify-center gap-2">
                        <svg aria-hidden="true" className="w-4 h-4 animate-spin" fill="none" viewBox="0 0 24 24">
                          <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                          <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
                        </svg>
                        {t("step_identity_scanning")}
                      </span>
                    ) : (
                      t("step_identity_scan_back")
                    )}
                  </button>

                  <button
                    onClick={() => {
                      // Passer directement à la confirmation sans verso
                      setExtracted(frontResult);
                      setPhase("confirm");
                    }}
                    className="text-sm text-ink/50 hover:text-ink underline underline-offset-2 transition-colors"
                  >
                    {t("step_identity_skip_back")}
                  </button>
                </div>
              </div>
            )}
          </>
        )}

        {phase === "confirm" && extracted && (
          <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-7 animate-stamp">
            <div className="flex flex-col gap-4">
              {/* Retake button */}
              <button
                type="button"
                onClick={handleRetake}
                className="text-sm text-ink/50 self-start hover:text-ink flex items-center gap-1 transition-colors"
              >
                <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M9 15L3 9m0 0l6-6M3 9h12a6 6 0 010 12h-3" />
                </svg>
                {t("step_identity_retake")}
              </button>

              {/* --- Confidence-based banners --- */}

              {/* Glare warning (always shown if detected) */}
              {(extracted as any).glare_detected && (
                <div className="rounded-seal-sm border border-brass/20 bg-brass/5 p-4 animate-rise">
                  <div className="flex items-center gap-2">
                    <svg aria-hidden="true" className="w-5 h-5 text-brass shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z" />
                    </svg>
                    <p className="text-sm font-medium text-brass-dark">{t("step_identity_glare_warning")}</p>
                  </div>
                </div>
              )}

              {isLowConfidence && (
                <div className="rounded-seal-sm border border-clay/20 bg-clay-mist p-4 animate-rise">
                  <div className="flex items-center gap-2 mb-1">
                    <svg aria-hidden="true" className="w-5 h-5 text-clay-dark shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
                    </svg>
                    <p className="text-sm font-medium text-clay-dark">{t("step_identity_enter_manually")}</p>
                  </div>
                  <p className="text-xs text-clay-dark/70 ml-7">{t("step_identity_confidence_low")}</p>
                </div>
              )}

              {isMediumConfidence && (
                <div className="rounded-seal-sm border border-brass/20 bg-brass/5 p-4 animate-rise">
                  <div className="flex items-center gap-2 mb-1">
                    <svg aria-hidden="true" className="w-5 h-5 text-brass shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
                    </svg>
                    <p className="text-sm font-medium text-brass-dark">{t("step_identity_confidence_medium")}</p>
                  </div>
                  <p className="text-xs text-brass-dark/70 ml-7">{t("step_identity_glare_warning")}</p>
                </div>
              )}

              {isHighConfidence && (
                <div className="rounded-seal-sm border border-ink/10 bg-ink/5 p-4 animate-rise">
                  <div className="flex items-center gap-2">
                    <svg aria-hidden="true" className="w-5 h-5 text-ink/40 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                    </svg>
                    <p className="text-sm font-medium text-ink/60">{t("step_identity_confidence_high")}</p>
                  </div>
                </div>
              )}

              {/* Mismatch warning */}
              {mismatchFields && (
                <div className="rounded-seal-sm border border-brass/20 bg-brass/5 p-4 animate-rise">
                  <div className="flex items-center gap-2 mb-1">
                    <svg aria-hidden="true" className="w-5 h-5 text-brass shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
                    </svg>
                    <p className="text-sm font-medium text-brass-dark">{t("step_identity_mismatch_title")}</p>
                  </div>
                  <p className="text-xs text-brass-dark/70 ml-7">
                    {t("step_identity_mismatch_hint")}
                  </p>
                </div>
              )}

              {/* Confirmation label */}
              <p className="text-ink/60 text-sm font-medium">
                {isLowConfidence ? t("step_identity_enter_manually") : t("step_identity_confirm_label")}
              </p>

              {/* Fields */}
              {ALL_FIELDS.map((field) => {
                const isChecksumField = checksumFields.has(field);
                const isMismatch = mismatchFields?.[field] ?? false;
                const isCorrected = correctedFields.has(field);
                const suggestion = suggestions[field];

                let borderClass = "border-stone-dark/40";
                if (isMismatch || isChecksumField) {
                  borderClass = "border-brass/50 bg-brass/5 ring-1 ring-brass/20";
                } else if (isCorrected) {
                  borderClass = "border-ink/30 bg-ink/[0.02] ring-1 ring-ink/10";
                }

                return (
                  <div key={field} className="flex flex-col gap-0.5">
                    <label className="flex flex-col gap-1 text-sm">
                      <span className="font-medium text-ink/70">
                        {FIELD_LABELS[field] ?? field.replace("_", " ")}
                        {isChecksumField && (
                          <span className="ml-1.5 text-xs text-brass-dark/70 font-normal">
                            ({t("step_identity_checksum_field_error").replace("⚠ ", "")})
                          </span>
                        )}
                      </span>
                      <input
                        value={extracted[field] ?? ""}
                        onChange={(e) => handleFieldChange(field, e.target.value)}
                        className={`border rounded-seal-sm px-4 py-2.5 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all ${borderClass}`}
                      />
                    </label>
                    {suggestion && (
                      <button
                        type="button"
                        onClick={() => handleApplySuggestion(field, suggestion)}
                        className="text-xs text-left text-brass-dark hover:text-brass mt-0.5 ml-1 underline underline-offset-2 transition-colors"
                      >
                        {t("step_identity_suggestion").replace("{value}", suggestion)}
                      </button>
                    )}
                    {isCorrected && !suggestion && (
                      <span className="text-xs text-ink/40 mt-0.5 ml-1">{t("step_identity_corrected")}</span>
                    )}
                  </div>
                );
              })}

              {/* Buttons */}
              <div className="mt-2 flex flex-col gap-2">
                <button
                  onClick={handleConfirm}
                  disabled={loading}
                  className="bg-brass hover:bg-brass-dark text-linen font-medium py-3.5 rounded-seal transition-all shadow-button active:scale-[0.98] disabled:opacity-40 disabled:shadow-none"
                >
                  {loading ? (
                    <span className="flex items-center justify-center gap-2">
                      <svg aria-hidden="true" className="w-4 h-4 animate-spin" fill="none" viewBox="0 0 24 24">
                        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
                      </svg>
                      {t("saving")}
                    </span>
                  ) : (
                    t("step_identity_confirm_btn")
                  )}
                </button>
                {mismatchFields && (
                  <button
                    onClick={handleContinueAnyway}
                    disabled={loading}
                    className="text-sm text-ink/60 border border-stone-dark/40 rounded-seal py-3 hover:bg-stone hover:border-stone-dark/60 transition-all disabled:opacity-40"
                  >
                    {t("step_identity_continue_anyway")}
                  </button>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </main>
  );
}
