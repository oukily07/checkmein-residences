"use client";

import { clsx } from "clsx";

interface CardProps {
  children: React.ReactNode;
  className?: string;
  hover?: boolean;
  padding?: "sm" | "md" | "lg";
}

export function Card({ children, className, hover = false, padding = "md" }: CardProps) {
  return (
    <div
      className={clsx(
        "rounded-seal border border-stone/70 bg-linen shadow-card",
        {
          "p-4": padding === "sm",
          "p-5 md:p-6": padding === "md",
          "p-6 md:p-8": padding === "lg",
          "card-hover cursor-pointer": hover,
        },
        className
      )}
    >
      {children}
    </div>
  );
}

export function CardHeader({
  icon,
  title,
  action,
  className,
}: {
  icon?: React.ReactNode;
  title: string;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={clsx("flex items-center gap-3 pb-4 mb-5 border-b border-stone/60", className)}>
      {icon && (
        <div className="seal-ring shrink-0">
          <span className="text-brass">{icon}</span>
        </div>
      )}
      <h2 className="text-sm font-semibold text-ink">{title}</h2>
      {action && <div className="ml-auto">{action}</div>}
    </div>
  );
}
