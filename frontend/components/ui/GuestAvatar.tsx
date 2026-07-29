"use client";

import { clsx } from "clsx";

interface GuestAvatarProps {
  firstName?: string | null;
  lastName?: string | null;
  email?: string | null;
  size?: "sm" | "md" | "lg";
  className?: string;
}

const sizeMap = {
  sm: "w-8 h-8 rounded-seal-sm text-xs",
  md: "w-10 h-10 rounded-seal-sm text-sm",
  lg: "w-12 h-12 rounded-seal text-base",
};

const colors = [
  "bg-brass/15 text-brass-dark",
  "bg-verde-mist text-verde-dark",
  "bg-clay-mist text-clay-dark",
  "bg-stone-dark/20 text-ink/60",
  "bg-brass/10 text-brass-dark",
  "bg-verde/10 text-verde",
  "bg-stone text-ink/50",
];

export function GuestAvatar({
  firstName,
  lastName,
  email,
  size = "md",
  className,
}: GuestAvatarProps) {
  const initials =
    firstName || lastName
      ? `${(firstName ?? "")[0] ?? ""}${(lastName ?? "")[0] ?? ""}`.toUpperCase().trim() || "?"
      : (email?.[0]?.toUpperCase() ?? "?");
  const color = colors[initials.charCodeAt(0) % colors.length];

  return (
    <div
      className={clsx(
        "flex items-center justify-center font-display font-semibold shrink-0",
        sizeMap[size],
        color,
        className
      )}
    >
      {initials}
    </div>
  );
}
