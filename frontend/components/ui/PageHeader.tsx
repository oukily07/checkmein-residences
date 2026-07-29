"use client";

import { clsx } from "clsx";

interface PageHeaderProps {
  icon?: React.ReactNode;
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
  className?: string;
}

export function PageHeader({
  icon,
  title,
  subtitle,
  action,
  className,
}: PageHeaderProps) {
  return (
    <div className={clsx("flex items-start justify-between gap-4", className)}>
      <div className="flex items-center gap-4 min-w-0">
        {icon && (
          <div className="seal-ring shrink-0">
            <span className="text-brass">{icon}</span>
          </div>
        )}
        <div className="min-w-0">
          <h1 className="text-xl md:text-2xl font-display text-ink tracking-tight">
            {title}
          </h1>
          {subtitle && (
            <p className="text-sm text-ink/50 mt-1">{subtitle}</p>
          )}
        </div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
