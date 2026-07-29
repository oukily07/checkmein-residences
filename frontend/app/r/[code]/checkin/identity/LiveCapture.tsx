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
  // Tracks consecutive good-quality frames.  After 2 in a row (~800 ms),
  // capture fires automatically — no tap needed.  Resets if quality dips.
  const goodFrameCountRef = useRef(0);
  const autoCaptureFiredRef = useRef(false);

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

      const result = runQualityCheck(video, canvas);
      setQuality(result);

      // Auto-capture: trigger after 2 consecutive good frames (~800 ms)
      // so the guest doesn't need to tap the button when the document
      // is well-positioned (better UX, fewer blurry captures).
      if (result.ready && !autoCaptureFiredRef.current) {
        goodFrameCountRef.current++;
        if (goodFrameCountRef.current >= 2) {
          autoCaptureFiredRef.current = true;
          capture();
        }
      } else {
        goodFrameCountRef.current = 0;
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

  const MAX_CAPTURE_PX = 2048;

  const capture = useCallback(() => {
    if (capturedRef.current) return;
    capturedRef.current = true;

    const video = videoRef.current;
    if (!video) return;

    if (!video.videoWidth || !video.videoHeight || video.readyState < 2) {
      capturedRef.current = false;
      return;
    }

    let cw = video.videoWidth;
    let ch = video.videoHeight;
    if (Math.max(cw, ch) > MAX_CAPTURE_PX) {
      const s = MAX_CAPTURE_PX / Math.max(cw, ch);
      cw = Math.round(cw * s);
      ch = Math.round(ch * s);
    }

    const captureCanvas = document.createElement("canvas");
    captureCanvas.width = cw;
    captureCanvas.height = ch;
    const ctx = captureCanvas.getContext("2d");
    if (!ctx) {
      capturedRef.current = false;
      return;
    }

    ctx.drawImage(video, 0, 0, cw, ch);
    captureCanvas.toBlob(
      (blob) => {
        if (!blob) return;
        const file = new File([blob], "capture.jpg", { type: "image/jpeg" });
        stopStream();
        // Pass the latest quality snapshot so the backend can log
        // laplacianVariance for threshold calibration.
        onCapture(file, quality);
      },
      "image/jpeg",
      0.9,
    );
  }, [onCapture, quality]);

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

        {/* Guide overlay */}
        <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
          <div
            className="relative w-[75%] max-w-[320px]"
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
