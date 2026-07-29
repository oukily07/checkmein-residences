"use client";

import { forwardRef } from "react";
import { clsx } from "clsx";

interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  error?: string;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(
  ({ label, error, className, ...props }, ref) => {
    return (
      <label className="flex flex-col gap-1.5 text-sm">
        {label && <span className="font-medium text-ink/70">{label}</span>}
        <input
          ref={ref}
          className={clsx(
            "border rounded-seal-sm px-4 py-2.5 text-sm bg-linen transition-all duration-200",
            "focus:border-brass focus:ring-2 focus:ring-brass/15",
            error ? "border-clay/50 bg-clay-mist" : "border-stone-dark/40",
            className
          )}
          {...props}
        />
        {error && <p className="text-xs text-clay mt-0.5 font-medium">{error}</p>}
      </label>
    );
  }
);

Input.displayName = "Input";
