"use client";

import { clsx } from "clsx";

interface Step {
  label?: string;
}

interface StepProgressProps {
  steps: Step[];
  current: number;
  className?: string;
}

export function StepProgress({ steps, current, className }: StepProgressProps) {
  return (
    <div className={clsx("flex items-center justify-center gap-1.5", className)}>
      {steps.map((_, i) => {
        const completed = i < current;
        const active = i === current;
        return (
          <div key={i} className="flex items-center gap-1.5">
            {i > 0 && (
              <div
                className={clsx("w-8 h-px transition-colors duration-300", {
                  "bg-brass": completed,
                  "bg-brass/20": active,
                  "bg-stone-dark/30": i > current,
                })}
              />
            )}
            <div
              className={clsx(
                "w-2.5 h-2.5 rounded-full transition-all duration-300",
                completed && "bg-brass",
                active && "bg-brass shadow-[0_0_0_5px_rgba(164,124,43,0.12)]",
                i > current && "bg-stone-dark/30"
              )}
            />
          </div>
        );
      })}
    </div>
  );
}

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
