"use client";

import { clsx } from "clsx";

interface BadgeProps {
  children: React.ReactNode;
  variant?: "default" | "success" | "warning" | "error" | "info" | "brand";
  size?: "sm" | "md";
  dot?: boolean;
  className?: string;
}

const variants: Record<string, string> = {
  default: "bg-stone text-ink/60 ring-1 ring-stone-dark/30",
  success: "bg-verde-mist text-verde-dark ring-1 ring-verde/20",
  warning: "bg-brass/10 text-brass-dark ring-1 ring-brass/20",
  error: "bg-clay-mist text-clay-dark ring-1 ring-clay/20",
  info: "bg-brass/8 text-ink/60 ring-1 ring-brass/15",
  brand: "bg-brass/10 text-brass-dark ring-1 ring-brass/20",
};

const dotColors: Record<string, string> = {
  default: "bg-ink/30",
  success: "bg-verde",
  warning: "bg-brass",
  error: "bg-clay",
  info: "bg-brass/50",
  brand: "bg-brass",
};

export function Badge({
  children,
  variant = "default",
  size = "md",
  dot = false,
  className,
}: BadgeProps) {
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1.5 font-medium leading-none",
        size === "sm" ? "text-[10px] px-2 py-1 rounded-seal-full" : "text-xs px-2.5 py-1.5 rounded-seal-full",
        variants[variant],
        className
      )}
    >
      {dot && <span className={clsx("w-1.5 h-1.5 rounded-full", dotColors[variant])} />}
      {children}
    </span>
  );
}

