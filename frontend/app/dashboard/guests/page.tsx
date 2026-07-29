"use client";

import { useEffect, useState } from "react";
import { api, Guest } from "@/lib/api";
import { GuestAvatar, ListSkeleton, ErrorBlock } from "@/components/ui";

export default function GuestsPage() {
  const [guests, setGuests] = useState<Guest[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    const handle = setTimeout(() => {
      api
        .listGuests(search || undefined)
        .then(setGuests)
        .catch(() => setError("Impossible de charger les clients"))
        .finally(() => setLoading(false));
    }, 300);
    return () => clearTimeout(handle);
  }, [search]);

  return (
    <div className="max-w-3xl animate-reveal space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-2xl lg:text-3xl font-display italic text-ink tracking-tight">
          Clients
        </h1>
        <p className="concierge-label mt-1">
          {guests.length} client{guests.length !== 1 ? "s" : ""} enregistré{guests.length !== 1 ? "s" : ""}
        </p>
      </div>

      {/* Search bar */}
      <div className="relative max-w-sm">
        <svg
          className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-ink/30 pointer-events-none"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={1.2}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M21 21l-5.197-5.197m0 0A7.5 7.5 0 105.196 5.196a7.5 7.5 0 0010.607 10.607z"
          />
        </svg>
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Rechercher par nom ou email..."
          className="w-full border border-stone-dark/40 rounded-seal-sm pl-10 pr-4 py-2.5 text-sm bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
        />
      </div>

      {error && <ErrorBlock message={error} />}

      {/* Guest list */}
      <div className="space-y-3">
        {loading ? (
          <ListSkeleton rows={3} />
        ) : guests.length === 0 ? (
          <div className="bg-linen rounded-seal shadow-card p-10 text-center border border-stone/70">
            <div className="seal-ring w-16 h-16 mx-auto mb-4">
              <svg className="w-8 h-8 text-brass/40" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M15 19.128a9.38 9.38 0 002.625.372 9.337 9.337 0 004.121-.952 4.125 4.125 0 00-7.533-2.493M15 19.128v-.003c0-1.113-.285-2.16-.786-3.07M15 19.128v.106A12.318 12.318 0 018.624 21c-2.331 0-4.512-.645-6.374-1.766l-.001-.109a6.375 6.375 0 0111.964-3.07M12 6.375a3.375 3.375 0 11-6.75 0 3.375 3.375 0 016.75 0zm8.25 2.25a2.625 2.625 0 11-5.25 0 2.625 2.625 0 015.25 0z" />
              </svg>
            </div>
            <p className="text-ink/70 text-sm font-medium">
              {search ? "Aucun client trouvé" : "Aucun client pour le moment"}
            </p>
            <p className="text-ink/40 text-xs mt-1">
              {search
                ? "Essaie de modifier ta recherche."
                : "Les clients apparaîtront ici lors de leur enregistrement."}
            </p>
          </div>
        ) : (
          guests.map((guest, idx) => {
            const name =
              guest.first_name || guest.last_name
                ? `${guest.first_name ?? ""} ${guest.last_name ?? ""}`.trim()
                : "Client sans nom";
            return (
              <div
                key={guest.id}
                className="bg-linen rounded-seal shadow-card p-4 card-hover border border-stone/70"
                style={{ animation: `rise 0.3s ease-out ${idx * 40}ms both` }}
              >
                <div className="flex items-center gap-4">
                  <GuestAvatar
                    firstName={guest.first_name}
                    lastName={guest.last_name}
                    email={guest.email}
                  />
                  <div className="flex-1 min-w-0">
                    <p className="font-medium text-sm text-ink truncate">{name}</p>
                    <p className="text-xs text-ink/40 mt-0.5">
                      {[guest.email, guest.phone].filter(Boolean).join(" · ") || "Aucun contact"}
                    </p>
                  </div>
                  {guest.nationality && (
                    <span className="text-xs text-ink/40 bg-stone rounded-seal-sm px-2.5 py-1 shrink-0">
                      {guest.nationality}
                    </span>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
