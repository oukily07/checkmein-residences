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
  /** True when a card-shaped document is detected in the frame (see
   *  ``detectDocument``).  This is the gate that stops auto-capture from
   *  firing on an empty desk / wall: the photo is only "ready" once the
   *  document's edges and corners are actually visible. */
  document: boolean;
  /** 0..4 — corners of the detected document box with border-edge evidence. */
  cornersVisible: number;
  /** Fraction of the frame covered by the detected document box. */
  coverage: number;
  /** True only when brightness AND sharpness AND document presence are OK. */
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
// Document presence (edges / corners)
// ---------------------------------------------------------------------------

/** Downsample width for the document-presence sample.  Larger than the blur
 *  sample so the card edges stay well resolved, still small enough to be
 *  cheap on a phone (a few MB of pixel reads per check, 2.5×/s). */
const DOC_SAMPLE_WIDTH = 200;

/** Fraction of the frame that the detected box must cover.  The guide is
 *  ~75 % of the viewport, so a well-framed card lands around 0.3–0.6.  Below
 *  this the card is too small / too far — the guest must move closer. */
const MIN_DOC_COVERAGE = 0.22;
/** Above this the "card" overflows the guide (too close) or it's not a
 *  document at all but the whole scene (texture, desk…).  A card exactly
 *  inside the guide lands at ~0.77 (0.88 × 0.88 of the sample). */
const MAX_DOC_COVERAGE = 0.9;
/** Box aspect ratio must be within ±50 % of the target card ratio.  Loose on
 *  purpose: the phone is rarely perfectly perpendicular to the card. */
const DOC_ASPECT_TOLERANCE = 0.5;
/** Minimum corners of the box with border-edge evidence.  >=2 keeps a
 *  white-card-on-white-desk from failing (weak border) while still rejecting
 *  scattered textures, which rarely have edge structure at their box corners. */
const MIN_DOC_CORNERS = 2;

export interface DocumentDetection {
  detected: boolean;
  /** Fraction of the frame covered by the detected document box. */
  coverage: number;
  /** Aspect ratio (w/h) of the detected box. */
  boxAspect: number;
  /** 0..4 — corners of the box with border-edge evidence. */
  cornersVisible: number;
}

/** Detect a card-shaped document in a grayscale frame (pure, no DOM).

 * Strategy: a document in the frame is a large, roughly centered rectangle
 * of high-contrast edge activity whose border runs near the four corners of
 * its bounding box.  The phone pointing at an empty wall / desk / floor
 * produces either no edges (blank) or a full-frame texture — both rejected.
 *
 * ``gray`` values are luma in 0..1 (see :func:`grayscaleFrame`).  Feed it the
 * guide-shaped view (not the raw video): :func:`grayscaleFrame` crops to what
 * the guest sees, so a card inside the guide fills a large, comparable
 * portion of the sample and ``boxAspect`` is meaningful.
 */
export function detectDocument(
  gray: Float32Array,
  width: number,
  height: number,
  targetAspect: number,
): DocumentDetection {
  const notFound: DocumentDetection = { detected: false, coverage: 0, boxAspect: 0, cornersVisible: 0 };
  const n = width * height;
  if (n === 0 || gray.length < n || width < 4 || height < 4) return notFound;

  // --- Sobel magnitude (normalized 0..1) -------------------------------
  const edge = new Float32Array(n);
  let maxEdge = 0;
  for (let y = 1; y < height - 1; y++) {
    for (let x = 1; x < width - 1; x++) {
      const i = y * width + x;
      const gx =
        -gray[i - width - 1] - 2 * gray[i - 1] - gray[i + width - 1]
        + gray[i - width + 1] + 2 * gray[i + 1] + gray[i + width + 1];
      const gy =
        -gray[i - width - 1] - 2 * gray[i - width] - gray[i - width + 1]
        + gray[i + width - 1] + 2 * gray[i + width] + gray[i + width + 1];
      const mag = Math.sqrt(gx * gx + gy * gy);
      edge[i] = mag;
      if (mag > maxEdge) maxEdge = mag;
    }
  }
  if (maxEdge < 1e-3) return notFound; // blank frame — nothing to see

  // Strong-edge threshold: relative to the strongest edge (the card border),
  // with a small floor so faint noise never passes.
  const threshold = Math.max(maxEdge * 0.35, 0.03);

  // --- Row / column activity profiles ---------------------------------
  const colFrac = new Float32Array(width);
  const rowFrac = new Float32Array(height);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (edge[y * width + x] > threshold) {
        colFrac[x]++;
        rowFrac[y]++;
      }
    }
  }
  for (let x = 0; x < width; x++) colFrac[x] /= height;
  for (let y = 0; y < height; y++) rowFrac[y] /= width;

  // --- Bounding box of edge activity -----------------------------------
  const ACTIVE_LINE = 0.06; // ≥6 % of the line is a strong edge
  let minX = width;
  let maxX = -1;
  let minY = height;
  let maxY = -1;
  for (let x = 0; x < width; x++) {
    if (colFrac[x] >= ACTIVE_LINE) {
      if (x < minX) minX = x;
      if (x > maxX) maxX = x;
    }
  }
  for (let y = 0; y < height; y++) {
    if (rowFrac[y] >= ACTIVE_LINE) {
      if (y < minY) minY = y;
      if (y > maxY) maxY = y;
    }
  }
  if (maxX < minX || maxY < minY) return notFound;

  const boxW = maxX - minX + 1;
  const boxH = maxY - minY + 1;
  const coverage = (boxW * boxH) / (width * height);
  const boxAspect = boxW / boxH;

  // --- Centered enough (the guide sits in the middle of the viewport) ---
  const centerX = (minX + maxX) / 2;
  const centerY = (minY + maxY) / 2;
  const centered =
    Math.abs(centerX - width / 2) <= 0.28 * width &&
    Math.abs(centerY - height / 2) <= 0.28 * height;

  // --- Box fully inside the frame → the card's corners are visible -----
  // A card cut off by the frame edge has its box touching the frame edge;
  // reject it so auto-capture only fires with all corners in view.
  const boxInsideFrame =
    minX > 1 && maxX < width - 2 && minY > 1 && maxY < height - 2;

  // --- Corner evidence: strong edges near the 4 box corners ------------
  // A real document has its border running through every corner; scattered
  // background texture does not.
  const patchX = Math.max(2, Math.round(boxW * 0.1));
  const patchY = Math.max(2, Math.round(boxH * 0.1));
  const corners = [
    [minX, minY],
    [maxX, minY],
    [minX, maxY],
    [maxX, maxY],
  ] as const;
  let cornersVisible = 0;
  for (const [cx, cy] of corners) {
    let hits = 0;
    for (let dy = -patchY; dy <= patchY; dy++) {
      for (let dx = -patchX; dx <= patchX; dx++) {
        const px = cx + dx;
        const py = cy + dy;
        if (px < 0 || px >= width || py < 0 || py >= height) continue;
        if (edge[py * width + px] > threshold) hits++;
      }
    }
    if (hits >= 2) cornersVisible++;
  }

  const detected =
    centered &&
    boxInsideFrame &&
    coverage >= MIN_DOC_COVERAGE &&
    coverage <= MAX_DOC_COVERAGE &&
    boxAspect >= targetAspect * (1 - DOC_ASPECT_TOLERANCE) &&
    boxAspect <= targetAspect * (1 + DOC_ASPECT_TOLERANCE) &&
    cornersVisible >= MIN_DOC_CORNERS;

  return { detected, coverage, boxAspect, cornersVisible };
}

// ---------------------------------------------------------------------------
// Orchestrator
// ---------------------------------------------------------------------------

/** Draw the video frame AS THE GUEST SEES IT — object-cover into a sample at
 *  the guide's aspect ratio — and return it as a grayscale Float32Array
 *  (luma 0..1).
 *
 *  Sampling the guide-shaped view is essential: a correctly framed card fills
 *  the guide, but on a portrait phone that is only ~30 % of the LANDSCAPE
 *  video's width (object-cover crops the sides).  Sampling the raw video at
 *  its own aspect would leave the card at ~10-15 % of the sample area → its
 *  coverage would never pass → auto-capture would never fire.  By drawing
 *  object-cover into a canvas with the same aspect as the guide, a card
 *  inside the guide fills a large, comparable portion of the sample. */
function grayscaleFrame(
  video: HTMLVideoElement,
  canvas: HTMLCanvasElement,
  width: number,
  targetAspect: number,
): { gray: Float32Array; width: number; height: number } | null {
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;

  const vw = video.videoWidth || 0;
  const vh = video.videoHeight || 0;
  if (!vw || !vh) return null;

  const height = Math.max(8, Math.round(width / targetAspect));
  canvas.width = width;
  canvas.height = height;
  // Replicate the CSS `object-cover` of the <video>: scale the feed so it
  // covers the sample and center it.  Only the central band the guest sees is
  // measured — exactly the region the guide sits in.
  const scale = Math.max(width / vw, height / vh);
  const sw = vw * scale;
  const sh = vh * scale;
  ctx.drawImage(video, (width - sw) / 2, (height - sh) / 2, sw, sh);
  const { data } = ctx.getImageData(0, 0, width, height);

  const gray = new Float32Array(width * height);
  for (let i = 0, p = 0; i < data.length; i += 4, p++) {
    gray[p] = (LUMA_R * data[i] + LUMA_G * data[i + 1] + LUMA_B * data[i + 2]) / 255;
  }
  return { gray, width, height };
}

/** Draw the current video frame to an off-screen canvas and run all checks.
 *
 * Returns a `QualityResult` summarising brightness, sharpness, document
 * presence, and overall readiness.  ``ready`` is true only when ALL THREE are
 * satisfied — an empty wall or desk may be bright and sharp, but it carries
 * no document, so auto-capture will not fire.
 *
 * ``targetAspect`` is the card ratio the guide expects (passport ≈ 1.42,
 * national ID ≈ 1.59) — used by :func:`detectDocument`.
 *
 * Call this from a `setInterval` (~400 ms), not from `requestAnimationFrame`
 * — checking every frame heats up cheap Android phones for no benefit. */
export function runQualityCheck(
  video: HTMLVideoElement,
  canvas: HTMLCanvasElement,
  targetAspect: number,
): QualityResult {
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    return {
      brightness: "ok",
      sharpness: "ok",
      document: false,
      cornersVisible: 0,
      coverage: 0,
      laplacianVariance: 0,
      ready: false,
    };
  }

  // 1. Square sample for brightness + sharpness (aspect-irrelevant, cheap).
  canvas.width = SAMPLE_SIZE;
  canvas.height = SAMPLE_SIZE;
  ctx.drawImage(video, 0, 0, SAMPLE_SIZE, SAMPLE_SIZE);
  const imageData = ctx.getImageData(0, 0, SAMPLE_SIZE, SAMPLE_SIZE);

  const brightness = checkBrightness(imageData);
  const sharpness = checkSharpness(imageData, SAMPLE_SIZE, SAMPLE_SIZE);

  // 2. Guide-shaped sample (object-cover view) for document presence.
  const sample = grayscaleFrame(video, canvas, DOC_SAMPLE_WIDTH, targetAspect);
  const doc = sample
    ? detectDocument(sample.gray, sample.width, sample.height, targetAspect)
    : { detected: false, coverage: 0, boxAspect: 0, cornersVisible: 0 };

  return {
    brightness,
    sharpness: sharpness.verdict,
    document: doc.detected,
    cornersVisible: doc.cornersVisible,
    coverage: doc.coverage,
    laplacianVariance: sharpness.variance,
    ready: brightness === "ok" && sharpness.verdict === "ok" && doc.detected,
  };
}
