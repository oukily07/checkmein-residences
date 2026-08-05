"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase";

/**
 * Page d'acceptation d'invitation (hôte / staff).
 *
 * Consomme le lien d'invitation Supabase (type=invite) : quand le lien
 * redirige vers /accept-invite, supabase-js traite le hash de session et
 * émet l'événement. On établit la session nous-mêmes (même contournement
 * que /reset-password : @supabase/ssr force flowType pkce alors que le
 * projet est en flux implicite) puis on affiche le formulaire de création
 * du mot de passe.
 *
 * Flux : le super admin invite → email Supabase → l'hôte clique → cette page
 * → mot de passe défini → redirection /login?account=created.
 */
export default function AcceptInvitePage() {
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [ready, setReady] = useState(false); // session d'invitation présente
  const [checked, setChecked] = useState(false); // vérification initiale terminée

  useEffect(() => {
    let mounted = true;
    const supabase = createClient();

    const finish = (ok: boolean) => {
      if (!mounted) return;
      setReady(ok);
      setChecked(true);
    };

    const prefName = (session: { user?: { user_metadata?: Record<string, unknown> } | null } | null) => {
      const meta = session?.user?.user_metadata;
      const name = typeof meta?.full_name === "string" ? meta.full_name : "";
      if (mounted && name) setFullName(name);
    };

    const establish = async () => {
      const hashParams = new URLSearchParams(window.location.hash.slice(1));
      const accessToken = hashParams.get("access_token");
      const code = new URLSearchParams(window.location.search).get("code");

      if (accessToken) {
        // Flux implicite (#access_token dans le hash) : on l'établit
        // nous-mêmes, comme sur /reset-password.
        const { data, error: err } = await supabase.auth.setSession({
          access_token: accessToken,
          refresh_token: hashParams.get("refresh_token") ?? "",
        });
        if (err) {
          setError(err.message);
        } else if (data.session) {
          prefName(data.session);
          finish(true);
        } else {
          finish(false);
        }
        // Retire les jetons de l'URL.
        window.history.replaceState({}, "", "/accept-invite");
        return;
      }

      if (code) {
        // Flux PKCE (?code=) : supabase-js gère l'échange, on attend juste.
        const { data, error: err } = await supabase.auth.exchangeCodeForSession(code);
        if (err) setError(err.message);
        prefName(data.session);
        finish(!!data.session);
        return;
      }

      // Ni token ni code : session déjà en place (accès direct à la page).
      const { data } = await supabase.auth.getSession();
      prefName(data.session);
      finish(!!data.session);
    };

    // Laisse d'abord supabase-js finir son initialisation (qui échoue sur le
    // hash implicite et vide la session) avant d'établir la session nous-mêmes.
    const t = setTimeout(establish, 600);

    return () => {
      mounted = false;
      clearTimeout(t);
    };
  }, []);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);

    if (!fullName.trim()) {
      setError("Le nom complet est obligatoire.");
      return;
    }
    if (password.length < 8) {
      setError("Le mot de passe doit contenir au moins 8 caractères.");
      return;
    }
    if (password !== confirm) {
      setError("Les deux mots de passe ne correspondent pas.");
      return;
    }

    setLoading(true);
    const supabase = createClient();

    // D'abord le nom (métadonnées), PUIS le mot de passe en dernier :
    // updateUser({password}) invalide la session côté Supabase.
    const { error: nameError } = await supabase.auth.updateUser({
      data: { full_name: fullName.trim() },
    });
    if (nameError) {
      setError(nameError.message);
      setLoading(false);
      return;
    }
    const { error: pwError } = await supabase.auth.updateUser({ password });
    setLoading(false);
    if (pwError) {
      setError(pwError.message);
      return;
    }

    // Compte activé : redirection propre vers la page de connexion.
    await supabase.auth.signOut();
    router.push("/login?account=created");
    router.refresh();
  }

  return (
    <main className="min-h-screen flex flex-col" style={{ backgroundColor: "#F7F4EE" }}>
      <div className="h-1 bg-seal-gradient opacity-80" />

      <div className="flex-1 flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm animate-reveal">
          <div className="text-center mb-10">
            <div className="seal-ring w-20 h-20 mx-auto mb-6">
              <svg
                className="w-10 h-10 text-brass"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={1}
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M15.75 5.25a3 3 0 013 3m3 0a6 6 0 01-7.029 5.912c-.563-.097-1.159.026-1.563.43L10.5 17.25H8.25v2.25H6v2.25H2.25v-2.818c0-.597.237-1.17.659-1.591l6.499-6.499c.404-.404.527-1 .43-1.563A6 6 0 1121.75 8.25z"
                />
              </svg>
            </div>
            <h1 className="text-3xl font-display italic text-ink tracking-wide">
              Activer votre compte
            </h1>
            <div className="divider-wax mt-4 mb-3">
              <div className="divider-wax-dot" />
            </div>
            <p className="text-ink/50 text-sm">
              Définissez votre mot de passe d&apos;accès à l&apos;administration
            </p>
          </div>

          <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-8 seal-stamp">
            {!checked ? (
              <p className="text-center text-sm text-ink/50 py-8">
                Vérification de l&apos;invitation…
              </p>
            ) : !ready ? (
              <div className="text-center">
                <p className="text-sm text-ink/70 mb-1">
                  {error ?? "Lien d'invitation invalide ou expiré."}
                </p>
                <p className="text-sm text-ink/50 mb-6">
                  Demande à votre administrateur de vous renvoyer une invitation.
                </p>
                <a
                  href="/login"
                  className="inline-block bg-[#0F172A] hover:bg-[#1e293b] text-white font-medium py-3 px-6 rounded-full transition-all"
                >
                  Retour à la connexion
                </a>
              </div>
            ) : (
              <form onSubmit={handleSubmit} className="flex flex-col gap-5">
                <label className="flex flex-col gap-1.5 text-sm">
                  <span className="font-medium text-ink/70">Nom complet</span>
                  <input
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Prénom et nom"
                    required
                    className="border border-stone/80 rounded-seal-sm px-4 py-3 bg-linen focus:border-ink/30 focus:ring-2 focus:ring-ink/10 transition-all"
                  />
                </label>

                <label className="flex flex-col gap-1.5 text-sm">
                  <span className="font-medium text-ink/70">Mot de passe</span>
                  <input
                    type="password"
                    required
                    autoComplete="new-password"
                    minLength={8}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Au moins 8 caractères"
                    className="border border-stone/80 rounded-seal-sm px-4 py-3 bg-linen focus:border-ink/30 focus:ring-2 focus:ring-ink/10 transition-all"
                  />
                </label>

                <label className="flex flex-col gap-1.5 text-sm">
                  <span className="font-medium text-ink/70">Confirmer le mot de passe</span>
                  <input
                    type="password"
                    required
                    autoComplete="new-password"
                    value={confirm}
                    onChange={(e) => setConfirm(e.target.value)}
                    placeholder="Répète le mot de passe"
                    className="border border-stone/80 rounded-seal-sm px-4 py-3 bg-linen focus:border-ink/30 focus:ring-2 focus:ring-ink/10 transition-all"
                  />
                </label>

                {error && (
                  <div className="flex items-center gap-2.5 text-clay-dark text-sm bg-clay-mist rounded-seal-sm px-4 py-3 border border-clay/20">
                    <svg
                      className="w-5 h-5 shrink-0"
                      fill="none"
                      viewBox="0 0 24 24"
                      stroke="currentColor"
                      strokeWidth={1.5}
                    >
                      <path
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z"
                      />
                    </svg>
                    <span>{error}</span>
                  </div>
                )}

                <button
                  type="submit"
                  disabled={loading}
                  className="mt-1 bg-[#0F172A] hover:bg-[#1e293b] text-white font-medium py-3.5 rounded-full transition-all active:scale-[0.98] disabled:opacity-40 disabled:transform-none"
                >
                  {loading ? "Création du compte…" : "Activer mon compte"}
                </button>
              </form>
            )}
          </div>

          <p className="text-center text-xs text-ink/30 mt-8">
            <span className="font-display italic text-ink/30 tracking-wide">CheckMeIn Résidences</span> &copy; {new Date().getFullYear()}
          </p>
        </div>
      </div>
    </main>
  );
}
