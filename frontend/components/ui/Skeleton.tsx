"use client";

import { clsx } from "clsx";

interface SkeletonProps {
  className?: string;
  variant?: "text" | "circular" | "rectangular";
  width?: string;
  height?: string;
}

export function Skeleton({ className, variant = "text", width, height }: SkeletonProps) {
  return (
    <div
      className={clsx(
        "shimmer-bg rounded",
        variant === "circular" && "rounded-full",
        className
      )}
      style={{ width, height }}
    />
  );
}

export function StatSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="rounded-seal border border-stone/70 bg-linen p-5">
          <Skeleton className="h-3 w-20 mb-3 rounded" />
          <Skeleton className="h-8 w-12 rounded" />
        </div>
      ))}
    </div>
  );
}

export function ListSkeleton({ rows = 4, avatar = true }: { rows?: number; avatar?: boolean }) {
  return (
    <div className="space-y-3 mt-6 animate-pulse">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="rounded-seal border border-stone/70 bg-linen p-4 flex items-center gap-4">
          {avatar && <Skeleton variant="circular" className="w-10 h-10 shrink-0" />}
          <div className="flex-1 space-y-2">
            <Skeleton className="h-4 w-2/5 rounded" />
            <Skeleton className="h-3 w-1/3 rounded" />
          </div>
          <Skeleton className="h-6 w-24 rounded-seal-full" />
        </div>
      ))}
    </div>
  );
}

export function PageSkeleton({
  header = true,
  stats = true,
  list = true,
}: {
  header?: boolean;
  stats?: boolean;
  list?: boolean;
}) {
  return (
    <div className="animate-pulse">
      {header && (
        <div className="flex items-center gap-3 mb-6">
          <Skeleton variant="circular" className="w-12 h-12" />
          <div>
            <Skeleton className="h-6 w-28 rounded mb-1.5" />
            <Skeleton className="h-3 w-56 rounded" />
          </div>
        </div>
      )}
      {stats && <StatSkeleton />}
      {list && <ListSkeleton />}
    </div>
  );
}
