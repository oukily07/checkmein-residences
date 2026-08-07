"use client";

import { useEffect, useState, useCallback } from "react";
import { api, ApiError, SuperResidence, ResetPasswordResult } from "@/lib/api";
import { Badge, Button, Toast, PageSkeleton } from "@/components/ui";
import { useI18n } from "@/lib/i18n/I18nProvider";

type ToastType = "success" | "error";

/** Extrait le champ `detail` d'une erreur API FastAPI (ou le statut en repli)
 * pour un toast lisible sans devtools. Ex. :
 *   {"detail": "SUPABASE_SERVICE_ROLE_KEY manquante sur Railway..."} */
function apiErrorMessage(err: unknown): string {
  if (!(err instanceof ApiError)) return "erreur inconnue";
  try {
    const body = JSON.parse(err.message.slice(err.message.indexOf(": ") + 2));
    if (body?.detail) return String(body.detail);
  } catch {
    /* le corps n'est pas du JSON — on retombe sur le statut */
  }
  return `HTTP ${err.status}`;
}

export default function SuperAdminPage() {
  const { locale } = useI18n();
  const [residences, setResidences] = useState<SuperResidence[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<{ msg: string; type: ToastType } | null>(null);

  const [togglingId, setTogglingId] = useState<string | null>(null);

  const [resettingId, setResettingId] = useState<string | null>(null);
  const [resetResults, setResetResults] = useState<{ residenceId: string; results: ResetPasswordResult[] } | null>(null);

  const [showCreate, setShowCreate] = useState(false);
  const [createName, setCreateName] = useState("");
  const [createEmail, setCreateEmail] = useState("");
  const [createFullName, setCreateFullName] = useState("");
  const [creating, setCreating] = useState(false);

  // Invitation d'un admin/staff sur une résidence EXISTANTE
  const [invitingResidence, setInvitingResidence] = useState<SuperResidence | null>(null);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteFullName, setInviteFullName] = useState("");
  const [inviteRole, setInviteRole] = useState<"admin" | "staff">("admin");
  const [inviting, setInviting] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    setError(null);
    api
      .listResidences()
      .then((res) => setResidences(res.residences))
      .catch(() => setError("Impossible de charger les résidences"))
      .finally(() => setLoading(false));
  }, []);

  useEffect(load, [load]);

  async function handleToggle(residenceId: string, currentActive: boolean) {
    setTogglingId(residenceId);
    setError(null);
    try {
      const res = await api.toggleResidenceService(residenceId, !currentActive);
      setResidences((prev) => prev.map((r) => (r.id === residenceId ? { ...r, is_active: res.is_active } : r)));
      setToast({ msg: `Service ${res.is_active ? "activé" : "désactivé"} pour ${res.residence_name}`, type: "success" });
    } catch {
      setToast({ msg: "Échec du changement de statut", type: "error" });
    } finally {
      setTogglingId(null);
    }
  }

  async function handleResetPassword(residenceId: string) {
    setResettingId(residenceId);
    setResetResults(null);
    try {
      const results = await api.resetAdminPassword(residenceId);
      setResetResults({ residenceId, results });
      const sent = results.filter((r) => r.email_sent).length;
      const failed = results.filter((r) => !r.email_sent).length;
      if (failed === 0) {
        setToast({ msg: `Email de réinitialisation envoyé à ${sent} admin(s)`, type: "success" });
      } else {
        setToast({ msg: `${sent} email(s) envoyés, ${failed} échec(s)`, type: failed > 0 ? "error" : "success" });
      }
    } catch {
      setToast({ msg: "Échec de la réinitialisation du mot de passe", type: "error" });
    } finally {
      setResettingId(null);
    }
  }

  async function handleCreateResidence(e: React.FormEvent) {
    e.preventDefault();
    if (!createName.trim() || !createEmail.trim() || !createFullName.trim()) return;
    setCreating(true);
    try {
      const res = await api.createResidenceWithAdmin({
        residence_name: createName.trim(),
        admin_email: createEmail.trim(),
        admin_full_name: createFullName.trim(),
      });
      if (res.email_sent) {
        setToast({ msg: `Résidence "${createName}" créée — invitation envoyée à ${createEmail}`, type: "success" });
      } else {
        // L'email n'est PAS parti (config Resend invalide ou compte déjà actif) :
        // on ne prétend pas que l'invitation est envoyée.
        setToast({
          msg: `Résidence créée mais ⚠️ ${res.email_note ?? "l'email d'invitation a échoué"}`,
          type: "error",
        });
      }
      setShowCreate(false);
      setCreateName("");
      setCreateEmail("");
      setCreateFullName("");
      load();
    } catch (err) {
      setToast({ msg: `Échec de la création de la résidence — ${apiErrorMessage(err)}`, type: "error" });
    } finally {
      setCreating(false);
    }
  }

  async function handleInvite(e: React.FormEvent) {
    e.preventDefault();
    if (!invitingResidence || !inviteEmail.trim() || !inviteFullName.trim()) return;
    setInviting(true);
    try {
      const res = await api.inviteStaff({
        email: inviteEmail.trim(),
        full_name: inviteFullName.trim(),
        role: inviteRole,
        residence_id: invitingResidence.id,
      });
      if (res.email_sent) {
        setToast({ msg: `Invitation envoyée à ${inviteEmail.trim()} (${invitingResidence.name})`, type: "success" });
      } else {
        // email_sent=false : l'email n'est PAS parti (config Resend invalide ou
        // compte déjà actif). Le compte est rattaché, mais on affiche la vérité.
        setToast({
          msg: `Invitation enregistrée mais ⚠️ ${res.note ?? "l'email n'a pas pu être envoyé"}`,
          type: "error",
        });
      }
      setInvitingResidence(null);
      setInviteEmail("");
      setInviteFullName("");
      setInviteRole("admin");
    } catch (err) {
      // Surface le vrai statut/détail API — le toast générique a masqué des
      // échecs (404 = backend pas à jour, 400 = residence_id manquant, 403 =
      // rôle, 500 = clé Supabase service-role cassée). On affiche maintenant
      // le détail exact pour diagnostiquer sans devtools.
      setToast({ msg: `Échec de l'envoi de l'invitation — ${apiErrorMessage(err)}`, type: "error" });
    } finally {
      setInviting(false);
    }
  }

  function fmtDate(iso: string) {
    return new Date(iso).toLocaleDateString(locale, { day: "numeric", month: "short", year: "numeric" });
  }

  const activeCount = residences.filter((r) => r.is_active).length;

  return (
    <div className="max-w-5xl animate-reveal space-y-6">
      {toast && <Toast message={toast.msg} type={toast.type} onClose={() => setToast(null)} />}

      {/* Header */}
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl lg:text-3xl font-display italic text-ink tracking-tight">
            Super Admin
          </h1>
          <p className="concierge-label mt-1">
            {residences.length} résidence{residences.length !== 1 ? "s" : ""} · {activeCount} actif{activeCount !== 1 ? "s" : ""}
            {residences.length - activeCount > 0 && ` · ${residences.length - activeCount} désactivé${residences.length - activeCount !== 1 ? "s" : ""}`}
          </p>
        </div>
        <Button
          icon={
            <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 4.5v15m7.5-7.5h-15" />
            </svg>
          }
          onClick={() => setShowCreate(true)}
        >
          Nouvelle résidence
        </Button>
      </div>

      {/* Stats */}
      {!loading && !error && residences.length > 0 && (
        <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
          <div className="bg-linen rounded-seal shadow-card p-5 card-hover border border-stone/70">
            <p className="text-2xl lg:text-3xl font-display text-ink tracking-tight">{residences.length}</p>
            <p className="concierge-label mt-1">Total résidences</p>
          </div>
          <div className="bg-linen rounded-seal shadow-card p-5 card-hover border border-stone/70">
            <p className="text-2xl lg:text-3xl font-display text-ink tracking-tight">{activeCount}</p>
            <p className="concierge-label mt-1">Actifs</p>
          </div>
          <div className="bg-linen rounded-seal shadow-card p-5 card-hover border border-stone/70">
            <p className="text-2xl lg:text-3xl font-display text-ink tracking-tight">{residences.length - activeCount}</p>
            <p className="concierge-label mt-1">Désactivés</p>
          </div>
        </div>
      )}

      {/* Error */}
      {error && (
        <div className="flex items-center gap-2 bg-clay-mist border border-clay/20 rounded-seal-sm px-4 py-3 text-sm text-clay-dark">
          <svg aria-hidden="true" className="w-4 h-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
          </svg>
          {error}
        </div>
      )}

      {/* Create residence modal */}
      {showCreate && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-ink/30 backdrop-blur-sm animate-fade-in">
          <div className="bg-linen rounded-seal p-6 w-full max-w-md shadow-elevated border border-stone/70">
            <div className="seal-ring w-10 h-10 mb-3">
              <svg aria-hidden="true" className="w-5 h-5 text-brass/70" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 21h19.5m-18-18v18m10.5-18v18m6-13.5V21M6.75 6.75h.75m-.75 3h.75m-.75 3h.75m3-6h.75m-.75 3h.75m-.75 3h.75M6.75 21v-3.375c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21" />
              </svg>
            </div>
            <h2 className="text-lg font-semibold text-ink mb-4">Créer une résidence + premier admin</h2>
            <form onSubmit={handleCreateResidence} className="flex flex-col gap-3">
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="font-medium text-ink/70">Nom de la résidence *</span>
                <input
                  value={createName}
                  onChange={(e) => setCreateName(e.target.value)}
                  placeholder="Résidences Salamanca"
                  required
                  className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 text-sm bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
                />
              </label>
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="font-medium text-ink/70">Email admin *</span>
                <input
                  type="email"
                  value={createEmail}
                  onChange={(e) => setCreateEmail(e.target.value)}
                  placeholder="admin@residence.com"
                  required
                  className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 text-sm bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
                />
              </label>
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="font-medium text-ink/70">Nom complet de l&apos;admin *</span>
                <input
                  value={createFullName}
                  onChange={(e) => setCreateFullName(e.target.value)}
                  placeholder="Ahmed Benali"
                  required
                  className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 text-sm bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
                />
              </label>
              <div className="flex justify-end gap-2 mt-2">
                <Button variant="secondary" onClick={() => setShowCreate(false)}>Annuler</Button>
                <Button type="submit" loading={creating}>Créer</Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Invite admin/staff modal */}
      {invitingResidence && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-ink/30 backdrop-blur-sm animate-fade-in">
          <div className="bg-linen rounded-seal p-6 w-full max-w-md shadow-elevated border border-stone/70">
            <div className="seal-ring w-10 h-10 mb-3">
              <svg aria-hidden="true" className="w-5 h-5 text-brass/70" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M21.75 6.75v10.5a2.25 2.25 0 01-2.25 2.25h-15a2.25 2.25 0 01-2.25-2.25V6.75m19.5 0A2.25 2.25 0 0019.5 4.5h-15a2.25 2.25 0 00-2.25 2.25m19.5 0v.243a2.25 2.25 0 01-1.07 1.916l-7.5 4.615a2.25 2.25 0 01-2.36 0L3.32 8.91a2.25 2.25 0 01-1.07-1.916V6.75" />
              </svg>
            </div>
            <h2 className="text-lg font-semibold text-ink mb-1">Inviter à {invitingResidence.name}</h2>
            <p className="text-xs text-ink/50 mb-4">
              Un email d&apos;invitation sera envoyé — le lien mène à la page de création du mot de passe.
            </p>
            <form onSubmit={handleInvite} className="flex flex-col gap-3">
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="font-medium text-ink/70">Email *</span>
                <input
                  type="email"
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  placeholder="hote@residence.com"
                  required
                  className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 text-sm bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
                />
              </label>
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="font-medium text-ink/70">Nom complet *</span>
                <input
                  value={inviteFullName}
                  onChange={(e) => setInviteFullName(e.target.value)}
                  placeholder="Ahmed Benali"
                  required
                  className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 text-sm bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
                />
              </label>
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="font-medium text-ink/70">Rôle</span>
                <select
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value as "admin" | "staff")}
                  className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 text-sm bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
                >
                  <option value="admin">Admin — gestion complète (host)</option>
                  <option value="staff">Staff — lecture seule</option>
                </select>
              </label>
              <div className="flex justify-end gap-2 mt-2">
                <Button variant="secondary" onClick={() => setInvitingResidence(null)}>Annuler</Button>
                <Button type="submit" loading={inviting}>Envoyer l&apos;invitation</Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Password reset detail modal */}
      {resetResults && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-ink/30 backdrop-blur-sm animate-fade-in">
          <div className="bg-linen rounded-seal p-6 w-full max-w-md shadow-elevated border border-stone/70">
            <div className="seal-ring w-10 h-10 mb-3">
              <svg aria-hidden="true" className="w-5 h-5 text-brass/70" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M15.75 5.25a3 3 0 013 3m3 0a6 6 0 01-7.029 5.912c-.563-.097-1.159.026-1.563.43L10.5 17.25H8.25v2.25H6v2.25H2.25v-2.818c0-.597.237-1.17.659-1.591l6.499-6.499c.404-.404.527-1 .43-1.563A6 6 0 1121.75 8.25z" />
              </svg>
            </div>
            <h2 className="text-lg font-semibold text-ink mb-3">Résultats de la réinitialisation</h2>
            <div className="flex flex-col gap-2 text-sm">
              {resetResults.results.map((r) => (
                <div key={r.user_id} className="flex items-center justify-between border-b border-stone/60 pb-2">
                  <span className="text-ink/60">{r.email || "(email introuvable)"}</span>
                  {r.email_sent ? (
                    <span className="text-verde font-medium">✓ Email envoyé</span>
                  ) : (
                    <span className="text-clay font-medium">✗ Échec</span>
                  )}
                </div>
              ))}
            </div>
            <Button variant="secondary" onClick={() => setResetResults(null)} className="mt-4">
              Fermer
            </Button>
          </div>
        </div>
      )}

      {/* Residence list */}
      <div className="space-y-3">
        {loading ? (
          <PageSkeleton header={false} stats={false} list={true} />
        ) : residences.length === 0 ? (
          <div className="bg-linen rounded-seal shadow-card p-10 text-center border border-stone/70">
            <div className="seal-ring w-16 h-16 mx-auto mb-4">
              <svg aria-hidden="true" className="w-8 h-8 text-brass/40" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 21h19.5m-18-18v18m10.5-18v18m6-13.5V21M6.75 6.75h.75m-.75 3h.75m-.75 3h.75m3-6h.75m-.75 3h.75m-.75 3h.75M6.75 21v-3.375c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21" />
              </svg>
            </div>
            <p className="text-ink/70 text-sm font-medium">Aucune résidence</p>
            <p className="text-ink/40 text-xs mt-1">Créez votre première résidence pour commencer.</p>
          </div>
        ) : (
          residences.map((r, idx) => (
            <div
              key={r.id}
              className="bg-linen rounded-seal shadow-card p-4 card-hover border border-stone/70"
              style={{ animation: `rise 0.3s ease-out ${idx * 40}ms both` }}
            >
              <div className="flex items-center gap-4">
                {/* Logo */}
                {r.logo_url ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={r.logo_url} alt="" className="w-10 h-10 rounded-seal-sm object-contain border border-stone/70 shrink-0" />
                ) : (
                  <div className="w-10 h-10 rounded-seal-sm bg-brass/10 flex items-center justify-center text-brass shrink-0">
                    <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 21h19.5m-18-18v18m10.5-18v18m6-13.5V21M6.75 6.75h.75m-.75 3h.75m-.75 3h.75m3-6h.75m-.75 3h.75m-.75 3h.75M6.75 21v-3.375c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21" />
                    </svg>
                  </div>
                )}

                {/* Info */}
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <p className="font-medium text-sm text-ink truncate">{r.name}</p>
                    <Badge variant={r.is_active ? "success" : "error"} dot size="sm">
                      {r.is_active ? "Actif" : "Désactivé"}
                    </Badge>
                  </div>
                  <p className="text-xs text-ink/40 mt-0.5">
                    {r.admin_count} admin{r.admin_count !== 1 ? "s" : ""} ·{" "}
                    {r.room_count} appartement{r.room_count !== 1 ? "s" : ""} ·{" "}
                    {r.checkin_count_24h} arrivée{r.checkin_count_24h !== 1 ? "s" : ""} aujourd&apos;hui ·{" "}
                    Créé le {fmtDate(r.created_at)}
                  </p>
                </div>

                {/* Actions */}
                <div className="flex items-center gap-2 shrink-0 flex-wrap justify-end">
                  <Button
                    variant={r.is_active ? "danger" : "secondary"}
                    size="sm"
                    onClick={() => handleToggle(r.id, r.is_active)}
                    disabled={togglingId === r.id}
                    loading={togglingId === r.id}
                  >
                    {r.is_active ? "Désactiver" : "Activer"}
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => setInvitingResidence(r)}
                  >
                    Inviter
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => handleResetPassword(r.id)}
                    disabled={resettingId === r.id}
                    loading={resettingId === r.id}
                  >
                    Réinit. mot de passe
                  </Button>
                </div>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
