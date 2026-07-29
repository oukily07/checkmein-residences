"use client";

import { clsx } from "clsx";
import { Button } from "./Button";

interface EmptyStateProps {
  icon: React.ReactNode;
  title: string;
  description: string;
  action?: {
    label: string;
    onClick?: () => void;
    href?: string;
  };
  className?: string;
}

export function EmptyState({ icon, title, description, action, className }: EmptyStateProps) {
  const inner = (
    <div className={clsx("rounded-seal border border-stone/70 bg-linen shadow-card p-10 md:p-12 text-center", className)}>
      <div className="seal-ring w-16 h-16 mx-auto mb-5">
        <span className="text-brass/60">{icon}</span>
      </div>
      <p className="text-ink/70 text-sm font-medium">{title}</p>
      <p className="text-ink/40 text-xs mt-1.5 max-w-xs mx-auto leading-relaxed">{description}</p>
      {action && (
        <div className="mt-6">
          <Button variant="primary" size="md" onClick={action.onClick}>
            {action.label}
          </Button>
        </div>
      )}
    </div>
  );

  if (action?.href) {
    const Link = require("next/link").default;
    return <Link href={action.href}>{inner}</Link>;
  }

  return inner;
}
