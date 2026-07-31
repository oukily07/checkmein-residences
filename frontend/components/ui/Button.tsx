"use client";

import { clsx } from "clsx";
import { forwardRef } from "react";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md" | "lg";
  loading?: boolean;
  icon?: React.ReactNode;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ children, variant = "primary", size = "md", loading, icon, className, disabled, ...props }, ref) => {
    return (
      <button
        ref={ref}
        disabled={disabled || loading}
        className={clsx(
          "inline-flex items-center justify-center gap-2 font-medium transition-all duration-300 select-none",
          "active:scale-[0.97] disabled:opacity-40 disabled:pointer-events-none disabled:active:scale-100",
          {
            "bg-brass hover:bg-brass-dark text-linen shadow-button": variant === "primary",
            "border border-stone-dark/40 text-ink hover:bg-linen-dark hover:border-stone-dark/60": variant === "secondary",
            "text-ink/50 hover:text-ink hover:bg-ink/[0.04]": variant === "ghost",
            "border border-clay/30 text-clay hover:bg-clay-mist hover:border-clay/50": variant === "danger",
          },
          {
            "py-2 px-4 text-xs rounded-seal-sm": size === "sm",
            "py-2.5 px-5 text-sm rounded-seal": size === "md",
            "py-3.5 px-7 text-sm rounded-seal": size === "lg",
          },
          className
        )}
        {...props}
      >
        {loading ? (
          <svg aria-hidden="true" className="w-4 h-4 animate-spin" fill="none" viewBox="0 0 24 24">
            <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
            <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
          </svg>
        ) : icon ? (
          icon
        ) : null}
        {children}
      </button>
    );
  }
);

Button.displayName = "Button";
