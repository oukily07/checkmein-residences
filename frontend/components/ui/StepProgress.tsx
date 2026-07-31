"use client";

import { clsx } from "clsx";

/**
 * Legacy 4-step numbered indicator — kept for existing check-in flow pages.
 * Redesigned with concierge mono + brass accents.
 */
export function StepNumbers({
  current,
  total = 4,
  className,
}: {
  current: number;
  total?: number;
  className?: string;
}) {
  return (
    <div className={clsx("flex items-center justify-center gap-2", className)}>
      {Array.from({ length: total }, (_, i) => (
        <div key={i} className="flex items-center gap-2">
          {i > 0 && (
            <div
              className={clsx("w-10 h-px transition-colors duration-300", {
                "bg-brass/30": i <= current,
                "bg-stone-dark/30": i > current,
              })}
            />
          )}
          <div
            className={clsx(
              "w-8 h-8 rounded-full flex items-center justify-center font-mono text-xs font-semibold transition-all duration-300",
              i < current
                ? "bg-brass text-linen shadow-sm"
                : i === current
                ? "bg-brass text-linen shadow-md scale-110"
                : "bg-stone text-ink/40"
            )}
          >
            {i < current ? "✓" : i + 1}
          </div>
        </div>
      ))}
    </div>
  );
}
