/** Client-side image quality checks for live camera capture.

Run on a throttled interval (~400 ms) against a small (200×200) off-screen
canvas sample so they stay cheap enough to run on any guest's phone without
heating it up or visibly stuttering the video preview.

Brightness and sharpness are checked independently.  Neither is a hard gate
(capture is always allowed, even if checks warn) — the confirm screen already
lets the guest fix OCR fields manually and retake if needed.

The blur threshold is the single trickiest number here — it needs to be
tuned against real phone captures before shipping (see note on
checkSharpness below).

References
----------
- Variance-of-Laplacian blur detection (PyImageSearch):
  https://pyimagesearch.com/2015/09/07/blur-detection-with-opencv/
*/

export interface QualityResult {
  brightness: "ok" | "too_dark" | "too_bright";
  sharpness: "ok" | "blurry";
  ready: boolean;
  /** Raw variance-of-Laplacian value — logged server-side for
   *  threshold calibration.  The BLUR_THRESHOLD in this file is
   *  a guessed starting number; after a few hundred real uploads,
   *  the 10th percentile variance across "accepted" photos tells
   *  you exactly where to set it. */
  laplacianVariance: number;
}

// Downsample to keep this cheap — full-resolution video frames are
// 1920×1080+ and we don't need that for brightness/blur estimation.
const SAMPLE_SIZE = 200;

// Standard luma coefficients (ITU-R BT.601).
const LUMA_R = 0.299;
const LUMA_G = 0.587;
const LUMA_B = 0.114;

// ---------------------------------------------------------------------------
// Brightness
// ---------------------------------------------------------------------------

export function checkBrightness(
  imageData: ImageData,
): "ok" | "too_dark" | "too_bright" {
  const { data } = imageData;
  const pixelCount = data.length / 4;
  if (pixelCount === 0) return "ok"; // edge case — empty frame

  let total = 0;
  for (let i = 0; i < data.length; i += 4) {
    // Weighted luma — more accurate than a simple average for human
    // perception of brightness, and better correlated with OCR-readability.
    total += LUMA_R * data[i] + LUMA_G * data[i + 1] + LUMA_B * data[i + 2];
  }
  const avg = total / pixelCount;

  if (avg < 60) return "too_dark";
  if (avg > 200) return "too_bright"; // also catches flash glare / direct sun
  return "ok";
}

// ---------------------------------------------------------------------------
// Sharpness (variance of Laplacian)
// ---------------------------------------------------------------------------

/** Threshold below which the frame is considered blurry.
 *
 * WARNING: this is a guessed starting number, NOT a validated value.
 * Variance-of-Laplacian is inherently camera / lighting-dependent (called out
 * directly in the PyImageSearch source this is based on).  Before shipping:
 *
 *   1. Capture ~20 test photos across the spectrum — clearly sharp, clearly
 *      blurry, borderline — on 2–3 different real phones.
 *   2. Log the computed variance for each.
 *   3. Pick a threshold that separates them, then re-test with a few more
 *      real guests during a soft launch and adjust.
 *
 * A threshold that's too aggressive will block guests from capturing perfectly
 * fine photos, which is worse for conversion than a slightly blurry accepted
 * photo (the confirm screen still lets them fix fields manually either way). */
const BLUR_THRESHOLD = 80;

export function checkSharpness(
  imageData: ImageData,
  width: number,
  height: number,
): { verdict: "ok" | "blurry"; variance: number } {
  // Build grayscale array from RGBA pixels.
  const gray = new Float32Array(width * height);
  const { data } = imageData;
  for (let i = 0, p = 0; i < data.length; i += 4, p++) {
    gray[p] = LUMA_R * data[i] + LUMA_G * data[i + 1] + LUMA_B * data[i + 2];
  }

  // Discrete Laplacian kernel: [[0,1,0],[1,-4,1],[0,1,0]]
  // Skip the outermost pixel ring (border pixels would read out of bounds).
  let sum = 0;
  let sumSq = 0;
  let n = 0;
  for (let y = 1; y < height - 1; y++) {
    for (let x = 1; x < width - 1; x++) {
      const idx = y * width + x;
      const lap =
        gray[idx - width] +  // above
        gray[idx + width] +  // below
        gray[idx - 1] +      // left
        gray[idx + 1] -      // right
        4 * gray[idx];       // center × -4

      sum += lap;
      sumSq += lap * lap;
      n++;
    }
  }

  if (n === 0) return { verdict: "ok", variance: 0 }; // edge case — degenerate image

  const mean = sum / n;
  const variance = sumSq / n - mean * mean;

  return {
    verdict: variance < BLUR_THRESHOLD ? "blurry" : "ok",
    variance: Math.round(variance),
  };
}

// ---------------------------------------------------------------------------
// Orchestrator
// ---------------------------------------------------------------------------

/** Draw the current video frame to an off-screen canvas and run all checks.
 *
 * Returns a `QualityResult` summarising brightness, sharpness, and overall
 * readiness.  The caller (LiveCapture component) decides what to show based
 * on these values.
 *
 * Call this from a `setInterval` (~400 ms), not from `requestAnimationFrame`
 * — checking every frame heats up cheap Android phones for no benefit. */
export function runQualityCheck(
  video: HTMLVideoElement,
  canvas: HTMLCanvasElement,
): QualityResult {
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    return { brightness: "ok", sharpness: "ok", laplacianVariance: 0, ready: true };
  }

  canvas.width = SAMPLE_SIZE;
  canvas.height = SAMPLE_SIZE;
  ctx.drawImage(video, 0, 0, SAMPLE_SIZE, SAMPLE_SIZE);
  const imageData = ctx.getImageData(0, 0, SAMPLE_SIZE, SAMPLE_SIZE);

  const brightness = checkBrightness(imageData);
  const sharpness = checkSharpness(imageData, SAMPLE_SIZE, SAMPLE_SIZE);

  return {
    brightness,
    sharpness: sharpness.verdict,
    laplacianVariance: sharpness.variance,
    ready: brightness === "ok" && sharpness.verdict === "ok",
  };
}
