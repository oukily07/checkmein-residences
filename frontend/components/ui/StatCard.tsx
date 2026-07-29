"use client";

import { clsx } from "clsx";
import Link from "next/link";

interface StatCardProps {
  label: string;
  value: number | string;
  href?: string;
  icon: React.ReactNode;
  className?: string;
}

export function StatCard({ label, value, href, icon, className }: StatCardProps) {
  const inner = (
    <div
      className={clsx(
        "rounded-seal border border-stone/70 bg-linen p-5 shadow-card card-hover group relative overflow-hidden",
        className
      )}
    >
      {/* Brass accent bar */}
      <div className="absolute inset-x-0 top-0 h-[2px] bg-brass/30" />
      <div className="flex items-start justify-between relative">
        <div>
          <p className="concierge-label mb-1">{label}</p>
          <p className="text-3xl font-display text-ink tracking-tight tabular-nums">
            {value}
          </p>
        </div>
        <div className="seal-ring group-hover:bg-brass/15 group-hover:border-brass/30 transition-all duration-300 shrink-0">
          <span className="text-brass/70 group-hover:text-brass transition-colors">
            {icon}
          </span>
        </div>
      </div>
    </div>
  );

  if (href) return <Link href={href}>{inner}</Link>;
  return inner;
}
