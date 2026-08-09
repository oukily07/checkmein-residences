"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { runQualityCheck, type QualityResult } from "@/lib/imageQuality";
import { useI18n } from "@/lib/i18n/I18nProvider";

export interface CaptureQuality {
  sharpness: "ok" | "blurry";
  brightness: "ok" | "too_dark" | "too_bright";
  laplacianVariance: number;
}

interface LiveCaptureProps {
  documentType: "passport" | "national_id";
  onCapture: (file: File, quality: CaptureQuality | null) => void;
  onFallback: () => void;
}

const CHECK_INTERVAL_MS = 400;
const ASPECT_RATIOS = { passport: "1.42 / 1", national_id: "1.59 / 1" } as const;
/** Numeric card ratios for document detection (same shapes as ASPECT_RATIOS). */
const ASPECT_RATIO_VALUES = { passport: 1.42, national_id: 1.59 } as const;

// Auto-capture only fires once the document has been detected as "ready" on
// GOOD_FRAMES_NEEDED consecutive checks AND at least MIN_AUTO_CAPTURE_DELAY_MS
// after the stream started.  The delay lets the phone's autofocus settle —
// without it a bright-but-empty first frame could trip the counter before the
// guest has even aimed at the card.  "Ready" itself already requires the
// card's edges/corners to be visible (see runQualityCheck), so an empty desk
// or wall never counts.
const GOOD_FRAMES_NEEDED = 3; // ~1.2 s stable document
const MIN_AUTO_CAPTURE_DELAY_MS = 1500;
const MAX_CAPTURE_PX = 2048;

/** Nombre de frames « ready » consécutives mises en tampon pendant le compte à
 *  rebours de la capture auto. Au déclenchement, c'est la PLUS NETTE (plus
 *  grande laplacianVariance) qui est émise — pas la frame à l'instant du
 *  déclenchement, qui peut tomber au milieu d'un mouvement de main. */
const BEST_FRAME_BUFFER = 4;

type BufferedFrame = { quality: QualityResult; canvas: HTMLCanvasElement };

/** Dessine la frame vidéo courante sur un canvas neuf, à la résolution de
 *  capture (longueur max 2048 px — même dimensionnement qu'avant). */
function drawFrameToCanvas(video: HTMLVideoElement | null): HTMLCanvasElement | null {
  if (!video || !video.videoWidth || !video.videoHeight || video.readyState < 2) {
    return null;
  }

  let cw = video.videoWidth;
  let ch = video.videoHeight;
  if (Math.max(cw, ch) > MAX_CAPTURE_PX) {
    const s = MAX_CAPTURE_PX / Math.max(cw, ch);
    cw = Math.round(cw * s);
    ch = Math.round(ch * s);
  }

  const canvas = document.createElement("canvas");
  canvas.width = cw;
  canvas.height = ch;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  ctx.drawImage(video, 0, 0, cw, ch);
  return canvas;
}

/** Frame la plus nette du tampon (par laplacianVariance). */
function pickBestFrame(frames: BufferedFrame[]): BufferedFrame | null {
  if (frames.length === 0) return null;
  return frames.reduce((best, f) =>
    f.quality.laplacianVariance > best.quality.laplacianVariance ? f : best
  );
}

export default function LiveCapture({ documentType, onCapture, onFallback }: LiveCaptureProps) {
  const { t } = useI18n();

  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const capturedRef = useRef(false);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const [quality, setQuality] = useState<QualityResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cameraReady, setCameraReady] = useState(false);

  // ----- Auto-capture when quality is good ---------------------------------
  // Tracks consecutive good-quality frames.  After GOOD_FRAMES_NEEDED in a row
  // (~1.2 s), capture fires automatically — no tap needed.  Resets if quality
  // dips.  qualityRef always holds the LATEST check result so capture() never
  // reads a stale state value from an older render.
  const goodFrameCountRef = useRef(0);
  const autoCaptureFiredRef = useRef(false);
  const qualityRef = useRef<QualityResult | null>(null);
  const cameraReadyAtRef = useRef(0);
  const frameBufferRef = useRef<BufferedFrame[]>([]);

  // ----- Camera setup ------------------------------------------------------
  useEffect(() => {
    let cancelled = false;

    async function start() {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          video: {
            facingMode: "environment",
            width: { ideal: 1920 },
            height: { ideal: 1080 },
          },
          audio: false,
        });

        if (cancelled) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }

        streamRef.current = stream;
        const video = videoRef.current;
        if (video) {
          video.srcObject = stream;
          video.onloadedmetadata = () => {
            video.play().catch(() => {});
            cameraReadyAtRef.current = performance.now();
            setCameraReady(true);
          };
        }
      } catch (err: unknown) {
        if (cancelled) return;
        if (err instanceof DOMException && err.name === "NotAllowedError") {
          setError(t("step_identity_camera_denied"));
        } else if (err instanceof DOMException && err.name === "NotFoundError") {
          setError(t("step_identity_camera_denied"));
        } else {
          setError(t("step_identity_camera_denied"));
        }
      }
    }

    start();

    return () => {
      cancelled = true;
      stopStream();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ----- Quality check interval + auto-capture ----------------------------
  useEffect(() => {
    if (!cameraReady) return;

    intervalRef.current = setInterval(() => {
      const video = videoRef.current;
      const canvas = canvasRef.current;
      if (!video || !canvas || video.readyState < 2) return;

      const result = runQualityCheck(video, canvas, ASPECT_RATIO_VALUES[documentType]);
      setQuality(result);
      qualityRef.current = result;

      // Auto-capture: only once the document has been detected as ready on
      // GOOD_FRAMES_NEEDED consecutive checks (stability) AND after the
      // autofocus settle delay.  "Ready" already requires the card's
      // edges/corners to be visible — an empty desk or wall never counts.
      // Each counted frame is snapshotted into a rolling buffer; at fire time
      // the SHARPEST one is emitted (best-of-N), not the live frame.
      const elapsed = performance.now() - cameraReadyAtRef.current;
      if (
        result.ready &&
        !autoCaptureFiredRef.current &&
        elapsed >= MIN_AUTO_CAPTURE_DELAY_MS
      ) {
        goodFrameCountRef.current++;
        const snap = drawFrameToCanvas(video);
        if (snap) {
          frameBufferRef.current.push({ quality: result, canvas: snap });
          if (frameBufferRef.current.length > BEST_FRAME_BUFFER) {
            frameBufferRef.current.shift();
          }
        }
        if (goodFrameCountRef.current >= GOOD_FRAMES_NEEDED) {
          autoCaptureFiredRef.current = true;
          const best = pickBestFrame(frameBufferRef.current);
          if (best) {
            emitFromCanvas(best.canvas, best.quality);
          } else {
            capture(); // tampon vide (imprévu) → frame live
          }
        }
      } else {
        goodFrameCountRef.current = 0;
        frameBufferRef.current = [];
      }
    }, CHECK_INTERVAL_MS);

    return () => {
      if (intervalRef.current) {
        clearInterval(intervalRef.current);
        intervalRef.current = null;
      }
    };
    // capture is intentionally excluded — including it would re-create the
    // interval on every re-render.  We use a ref-based approach instead:
    // autoCaptureFiredRef gates the fire-once, and capture() reads the latest
    // quality ref when called (the closure over quality at fire-time is fine).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cameraReady]);

  // ----- Helpers -----------------------------------------------------------
  function stopStream() {
    if (intervalRef.current) {
      clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
  }

  /** Encoder un canvas en JPEG et le remettre au parent. Marque la capture
   *  comme faite (bloque le bouton manuel ET la re-capture auto) puis arrête
   *  le flux. La frame live de capture manuelle est dessinée via
   *  drawFrameToCanvas ; la frame auto passe par pickBestFrame. */
  const emitFromCanvas = useCallback(
    (canvas: HTMLCanvasElement, quality?: CaptureQuality | null) => {
      capturedRef.current = true;
      canvas.toBlob(
        (blob) => {
          if (!blob) return;
          const file = new File([blob], "capture.jpg", { type: "image/jpeg" });
          frameBufferRef.current = [];
          stopStream();
          // Passe le dernier snapshot de qualité pour que le backend puisse
          // journaliser la laplacianVariance (calibration des seuils).
          onCapture(file, quality ?? qualityRef.current);
        },
        "image/jpeg",
        0.9,
      );
    },
    [onCapture],
  );

  const capture = useCallback(() => {
    if (capturedRef.current) return;
    capturedRef.current = true;

    const canvas = drawFrameToCanvas(videoRef.current);
    if (!canvas) {
      capturedRef.current = false;
      return;
    }
    emitFromCanvas(canvas);
  }, [emitFromCanvas]);

  const handleFallback = useCallback(() => {
    stopStream();
    onFallback();
  }, [onFallback]);

  // ----- Determine status message -----------------------------------------
  let statusMessage: string | null = null;
  let statusLevel: "good" | "warn" | "error" = "warn";
  if (error) {
    statusMessage = error;
    statusLevel = "error";
  } else if (quality) {
    if (quality.sharpness === "blurry") {
      statusMessage = t("step_identity_camera_blurry");
    } else if (quality.brightness === "too_dark") {
      statusMessage = t("step_identity_camera_dark");
    } else if (quality.brightness === "too_bright") {
      statusMessage = t("step_identity_camera_bright");
    } else if (!quality.document) {
      // Bright and sharp, but no card in the frame → guide the guest to aim.
      statusMessage = t("step_identity_camera_align");
    } else {
      statusMessage = t("step_identity_camera_looks_good");
      statusLevel = "good";
    }
  }

  // ----- Render -----------------------------------------------------------
  const isGood = quality?.ready ?? false;
  const docLabel = documentType === "passport" ? t("step_identity_passport") : t("step_identity_national_id");

  const cameraUI = (
    <div className="fixed inset-0 z-[60] bg-ink text-linen flex flex-col overflow-hidden">
      {/* Canvas caché pour les contrôles qualité */}
      <canvas ref={canvasRef} className="hidden" />

      {/* Vidéo — plein écran, derrière l'interface */}
      <video
        ref={videoRef}
        autoPlay
        playsInline
        muted
        className="absolute inset-0 w-full h-full object-cover"
      />

      {/* Dégradé de lisibilité en haut et en bas */}
      <div className="absolute inset-0 pointer-events-none bg-gradient-to-b from-ink/70 via-transparent to-ink/80" />

      {error ? (
        /* ── Erreur / refus caméra : écran plein dédié ── */
        <div className="relative z-20 flex-1 flex flex-col items-center justify-center gap-5 px-8 text-center">
          <div className="w-16 h-16 rounded-seal-full bg-clay/20 border border-clay/40 flex items-center justify-center">
            <svg aria-hidden="true" className="w-7 h-7 text-clay-light" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M15.75 10.5l4.72-4.72a.75.75 0 011.28.53v11.38a.75.75 0 01-1.28.53l-4.72-4.72M12 18.75H4.5a2.25 2.25 0 01-2.25-2.25V9m12.113 2.378a3 3 0 11-4.121 4.121M9 10.5h-.75" />
            </svg>
          </div>
          <p className="text-sm text-linen/90 leading-relaxed max-w-xs">{error}</p>
          <button
            onClick={handleFallback}
            className="mt-1 inline-flex items-center gap-2 bg-linen/10 hover:bg-linen/20 border border-linen/30 text-linen text-sm font-medium px-6 py-3 rounded-seal-full transition-colors active:scale-[0.98]"
          >
            <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path d="M3 16.5v2.25A2.25 2.25 0 005.25 21h13.5A2.25 2.25 0 0021 18.75V16.5m-13.5-9L12 3m0 0l4.5 4.5M12 3v13.5" />
            </svg>
            {t("step_identity_camera_upload")}
          </button>
        </div>
      ) : (
        <>
          {/* ── Barre du haut : titre + type de document + fermer ── */}
          <header className="relative z-20 flex items-center justify-between gap-3 px-5 pt-[max(env(safe-area-inset-top),1rem)] pb-3">
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-10 h-10 rounded-seal-full bg-linen/10 border border-linen/25 flex items-center justify-center shrink-0 backdrop-blur-sm">
                <svg aria-hidden="true" className="w-5 h-5 text-linen/90" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M6.827 6.175A2.31 2.31 0 015.186 7.23c-.38.054-.757.112-1.134.175C2.999 7.58 2.25 8.507 2.25 9.574V18a2.25 2.25 0 002.25 2.25h15A2.25 2.25 0 0021.75 18V9.574c0-1.067-.75-1.994-1.802-2.169a47.865 47.865 0 00-1.134-.175 2.31 2.31 0 01-1.64-1.055l-.822-1.316a2.192 2.192 0 00-1.736-1.039 48.774 48.774 0 00-5.232 0 2.192 2.192 0 00-1.736 1.039l-.821 1.316z" />
                  <path strokeLinecap="round" strokeLinejoin="round" d="M16.5 12.75a4.5 4.5 0 11-9 0 4.5 4.5 0 019 0z" />
                </svg>
              </div>
              <div className="min-w-0">
                <p className="font-display italic text-base text-linen leading-tight truncate">{t("step_identity_title")}</p>
                <p className="text-[11px] uppercase tracking-[0.18em] text-linen/50 font-mono mt-0.5 truncate">{docLabel}</p>
              </div>
            </div>
            <button
              onClick={handleFallback}
              aria-label={t("step_identity_camera_close")}
              className="w-10 h-10 rounded-seal-full bg-linen/10 border border-linen/25 flex items-center justify-center text-linen/80 hover:bg-linen/20 hover:text-linen transition-colors shrink-0 backdrop-blur-sm"
            >
              <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </header>

          {/* ── Zone du cadre : statut en direct + cadre centré ── */}
          <div className="relative z-10 flex-1 overflow-hidden flex flex-col items-center justify-center gap-7 px-8">
            {/* Chip de statut — reflète la qualité détectée (laiton → verde) */}
            <div
              className={`relative z-10 flex items-center gap-2.5 px-4 py-2 rounded-seal-full text-sm font-medium backdrop-blur-md border shadow-lg transition-colors duration-300 ${
                statusLevel === "good"
                  ? "bg-verde-dark/85 border-verde-light/50 text-linen"
                  : statusLevel === "error"
                    ? "bg-clay/85 border-clay-light/50 text-linen"
                    : "bg-ink/65 border-brass/40 text-linen"
              }`}
            >
              <span
                className={`w-2 h-2 rounded-full shrink-0 animate-pulse-soft ${
                  isGood ? "bg-linen" : "bg-brass-light"
                }`}
              />
              <span>{statusMessage ?? t("step_identity_camera_align")}</span>
            </div>

            {/* Cadre de capture */}
            <div
              className="relative"
              style={{ width: "min(86vw, 54vh)", aspectRatio: ASPECT_RATIOS[documentType] }}
            >
              {/* Scrim : tout ce qui est hors du cadre est assombri */}
              <div className="absolute -inset-3 shadow-[0_0_0_9999px_rgba(10,8,6,0.62),0_28px_90px_-16px_rgba(0,0,0,0.65)] pointer-events-none" />
              {/* Bordure arrondie */}
              <div
                className={`absolute inset-0 rounded-[1.5rem] border-2 transition-colors duration-300 ${
                  isGood ? "border-verde-light" : "border-linen/40"
                }`}
              />
              {/* Coins laiton → verde quand la carte est détectée */}
              <span
                className={`absolute -top-[2px] -left-[2px] w-7 h-7 rounded-tl-[1.5rem] border-t-[3px] border-l-[3px] transition-colors duration-300 ${
                  isGood ? "border-verde-light" : "border-brass-light"
                }`}
              />
              <span
                className={`absolute -top-[2px] -right-[2px] w-7 h-7 rounded-tr-[1.5rem] border-t-[3px] border-r-[3px] transition-colors duration-300 ${
                  isGood ? "border-verde-light" : "border-brass-light"
                }`}
              />
              <span
                className={`absolute -bottom-[2px] -left-[2px] w-7 h-7 rounded-bl-[1.5rem] border-b-[3px] border-l-[3px] transition-colors duration-300 ${
                  isGood ? "border-verde-light" : "border-brass-light"
                }`}
              />
              <span
                className={`absolute -bottom-[2px] -right-[2px] w-7 h-7 rounded-br-[1.5rem] border-b-[3px] border-r-[3px] transition-colors duration-300 ${
                  isGood ? "border-verde-light" : "border-brass-light"
                }`}
              />

              {/* Caméra pas encore prête : indicateur d'analyse */}
              {!cameraReady && (
                <div className="absolute inset-0 flex items-center justify-center">
                  <p className="text-linen/60 text-[11px] font-mono tracking-[0.3em] uppercase animate-pulse-soft">
                    {t("step_identity_scanning")}
                  </p>
                </div>
              )}
            </div>
          </div>

          {/* ── Panneau du bas : déclencheur + importer une photo ── */}
          <footer className="relative z-20 flex flex-col items-center gap-3 px-6 pt-3 pb-[max(env(safe-area-inset-bottom),1.5rem)]">
            <button
              onClick={capture}
              aria-label={t("step_identity_camera_looks_good")}
              className="relative w-[4.75rem] h-[4.75rem] rounded-full flex items-center justify-center transition-transform duration-200 active:scale-95"
            >
              <span
                className={`absolute inset-0 rounded-full border-4 transition-colors duration-300 ${
                  isGood ? "border-linen" : "border-linen/60"
                }`}
              />
              <span
                className={`absolute inset-[0.375rem] rounded-full transition-colors duration-300 ${
                  isGood ? "bg-brass-light shadow-[0_0_28px_rgba(196,160,74,0.65)]" : "bg-linen/85"
                }`}
              />
              <span
                className={`relative w-9 h-9 rounded-full border-2 transition-colors duration-300 ${
                  isGood ? "border-linen/70" : "border-ink/30"
                }`}
              />
            </button>

            <button
              onClick={handleFallback}
              className="text-sm text-linen/70 underline underline-offset-2 hover:text-linen transition-colors"
            >
              {t("step_identity_camera_upload")}
            </button>
          </footer>
        </>
      )}
    </div>
  );

  return createPortal(cameraUI, document.body);
}
