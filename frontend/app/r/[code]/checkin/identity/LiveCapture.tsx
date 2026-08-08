"use client";

import { useCallback, useEffect, useRef, useState } from "react";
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
  if (error) {
    return (
      <div className="flex flex-col items-center justify-center gap-4 py-16">
        <p className="text-sm text-clay text-center">{error}</p>
        <button onClick={handleFallback} className="text-sm text-brass underline">
          {t("step_identity_camera_upload")}
        </button>
      </div>
    );
  }

  const isGood = quality?.ready ?? false;

  return (
    <div className="fixed inset-0 z-50 bg-ink flex flex-col">
      {/* Hidden canvas for quality checks */}
      <canvas ref={canvasRef} className="hidden" />

      {/* Video viewport */}
      <div className="relative flex-1 overflow-hidden">
        <video
          ref={videoRef}
          autoPlay
          playsInline
          muted
          className="absolute inset-0 w-full h-full object-cover"
        />

        {/* Guide overlay — GRAND et CENTRÉ au milieu de l'écran (50 %).
            L'ancien cadre était plafonné à 320px et remonté par la barre du
            bas : d'où « trop petit, trop haut ». Taille = min(88vw, 60vh),
            sans plafond — il occupe presque toute la largeur. Le box-shadow
            immense assombrit tout ce qui est HORS du cadre → la carte ressort
            (scrim, UX classique de scan de pièce d'identité). */}
        <div className="absolute inset-0 pointer-events-none">
          <div
            className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[min(88vw,60vh)] shadow-[0_0_0_9999px_rgba(0,0,0,0.5)]"
            style={{ aspectRatio: ASPECT_RATIOS[documentType] }}
          >
            <div
              className={`absolute inset-0 rounded-seal border-2 border-dashed transition-colors duration-200 ${
                isGood ? "border-verde" : "border-linen/50"
              }`}
            />
            {/* Focus corner brackets - brass when good */}
            <span
              className={`absolute -top-0.5 -left-0.5 w-6 h-6 border-t-[3px] border-l-[3px] rounded-tl transition-colors duration-200 ${
                isGood ? "border-verde" : "border-linen/70"
              }`}
            />
            <span
              className={`absolute -top-0.5 -right-0.5 w-6 h-6 border-t-[3px] border-r-[3px] rounded-tr transition-colors duration-200 ${
                isGood ? "border-verde" : "border-linen/70"
              }`}
            />
            <span
              className={`absolute -bottom-0.5 -left-0.5 w-6 h-6 border-b-[3px] border-l-[3px] rounded-bl transition-colors duration-200 ${
                isGood ? "border-verde" : "border-linen/70"
              }`}
            />
            <span
              className={`absolute -bottom-0.5 -right-0.5 w-6 h-6 border-b-[3px] border-r-[3px] rounded-br transition-colors duration-200 ${
                isGood ? "border-verde" : "border-linen/70"
              }`}
            />

            {!cameraReady && (
              <div className="absolute inset-0 flex items-center justify-center">
                <p className="text-linen/50 text-sm font-mono tracking-widest animate-pulse">
                  {t("step_identity_scanning")}
                </p>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Bottom bar */}
      <div className="flex flex-col items-center gap-3 px-6 pb-8 pt-4">
        {statusMessage && (
          <p
            className={`text-sm font-medium px-4 py-1.5 rounded-seal-full transition-colors duration-200 ${
              statusLevel === "good"
                ? "bg-verde/80 text-linen"
                : statusLevel === "error"
                  ? "bg-clay/80 text-linen"
                  : "bg-brass/70 text-linen"
            }`}
          >
            {statusMessage}
          </p>
        )}

        <button
          onClick={capture}
          className={`w-16 h-16 rounded-full flex items-center justify-center transition-all duration-200 ${
            isGood
              ? "bg-linen shadow-lg scale-100"
              : "bg-linen/60 scale-90"
          }`}
          aria-label={t("step_identity_camera_looks_good")}
        >
          <span className={`w-12 h-12 rounded-full border-2 transition-colors ${
            isGood ? "border-verde" : "border-ink/20"
          }`} />
        </button>

        <button onClick={handleFallback} className="text-sm text-linen/60 underline underline-offset-2">
          {t("step_identity_camera_upload")}
        </button>
      </div>
    </div>
  );
}
