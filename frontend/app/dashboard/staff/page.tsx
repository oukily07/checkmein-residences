"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { Card, CardHeader, Button } from "@/components/ui";

export default function StaffPage() {
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [statusType, setStatusType] = useState<"success" | "error" | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleInvite(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setStatus("Envoi de l'invitation...");
    setStatusType(null);
    try {
      await api.inviteStaff({ email, full_name: fullName });
      setStatus(`Invitation envoyée à ${email}`);
      setStatusType("success");
      setEmail("");
      setFullName("");
    } catch {
      setStatus("Échec de l'envoi de l'invitation");
      setStatusType("error");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="max-w-2xl animate-reveal space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-2xl lg:text-3xl font-display italic text-ink tracking-tight">
          Équipe
        </h1>
        <p className="concierge-label mt-1">
          Inviter un membre du personnel
        </p>
      </div>

      {/* Invite form */}
      <Card>
        <CardHeader
          icon={
            <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M21.75 6.75v10.5a2.25 2.25 0 01-2.25 2.25h-15a2.25 2.25 0 01-2.25-2.25V6.75m19.5 0A2.25 2.25 0 0019.5 4.5h-15a2.25 2.25 0 00-2.25 2.25m19.5 0v.243a2.25 2.25 0 01-1.07 1.916l-7.5 4.615a2.25 2.25 0 01-2.36 0L3.32 8.91a2.25 2.25 0 01-1.07-1.916V6.75" />
            </svg>
          }
          title="Inviter par email"
        />
        <form onSubmit={handleInvite} className="flex flex-col gap-4">
          <div className="flex flex-col sm:flex-row gap-3">
            <input
              placeholder="Nom complet"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              required
              className="flex-1 border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 text-sm bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
            />
            <input
              type="email"
              placeholder="staff@hotel.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              className="flex-1 border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 text-sm bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
            />
          </div>
          <Button
            type="submit"
            loading={loading}
            icon={
              <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M21.75 6.75v10.5a2.25 2.25 0 01-2.25 2.25h-15a2.25 2.25 0 01-2.25-2.25V6.75m19.5 0A2.25 2.25 0 0019.5 4.5h-15a2.25 2.25 0 00-2.25 2.25m19.5 0v.243a2.25 2.25 0 01-1.07 1.916l-7.5 4.615a2.25 2.25 0 01-2.36 0L3.32 8.91a2.25 2.25 0 01-1.07-1.916V6.75" />
              </svg>
            }
            className="self-start"
          >
            Envoyer l'invitation
          </Button>
        </form>

        {/* Status message */}
        {status && (
          <div
            className={`mt-4 flex items-center gap-2 rounded-seal-sm px-4 py-3 text-sm ${
              statusType === "error"
                ? "bg-clay-mist text-clay-dark border border-clay/20"
                : statusType === "success"
                ? "bg-verde-mist text-verde-dark border border-verde/20"
                : "bg-stone text-ink/40 border border-stone-dark/30"
            }`}
          >
            {statusType === "error" && (
              <svg className="w-4 h-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
              </svg>
            )}
            {statusType === "success" && (
              <svg className="w-4 h-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
            )}
            {status}
          </div>
        )}
      </Card>

      {/* Info card */}
      <div className="bg-linen rounded-seal border border-stone/70 p-5">
        <div className="flex items-start gap-3">
          <div className="w-8 h-8 rounded-seal-sm bg-brass/10 flex items-center justify-center text-brass shrink-0 mt-0.5">
            <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z" />
            </svg>
          </div>
          <div className="text-xs text-ink/50 leading-relaxed">
            <p className="font-medium text-ink mb-1">Comment ça fonctionne</p>
            <p>
              Le membre de l&apos;équipe recevra un email de Supabase avec un lien pour
              définir son mot de passe. Une fois connecté, il aura accès au tableau de
              bord avec les permissions de son rôle.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
