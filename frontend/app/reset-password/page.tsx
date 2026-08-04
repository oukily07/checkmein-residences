"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase";

/**
 * Page de récupération de mot de passe.
 *
 * Consomme le lien de récupération Supabase (type=recovery) : quand le lien
 * redirige vers /reset-password, supabase-js traite le hash de session et
 * émet l'événement `PASSWORD_RECOVERY`. On affiche alors le formulaire
 * "nouveau mot de passe" et on applique le changement via updateUser().
 *
 * Utilisée aussi bien pour le super admin que pour les admins de résidence
 * (le lien de récupération Supabase pointe ici via redirect_to).
 */
export default function ResetPasswordPage() {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [ready, setReady] = useState(false); // session de récupération présente
  const [checked, setChecked] = useState(false); // vérification initiale terminée

  useEffect(() => {
    let mounted = true;
    const supabase = createClient();

    const { data: sub } = supabase.auth.onAuthStateChange((event, session) => {
      if (mounted && event === "PASSWORD_RECOVERY" && session) {
        setReady(true);
        setChecked(true);
      }
    });

    const finish = (ok: boolean) => {
      if (!mounted) return;
      setReady(ok);
      setChecked(true);
    };

    const establish = async () => {
      const hashParams = new URLSearchParams(window.location.hash.slice(1));
      const accessToken = hashParams.get("access_token");
      const code = new URLSearchParams(window.location.search).get("code");

      if (accessToken) {
        // Flux implicite (#access_token dans le hash) : @supabase/ssr force
        // flowType "pkce", donc supabase-js rejette ce hash et ne pose
        // aucune session (AuthPKCEGrantCodeExchangeError). On l'établit
        // nous-mêmes avec les mêmes jetons — le token de récupération est
        // valide, seul le mode de détection casse.
        const { data, error } = await supabase.auth.setSession({
          access_token: accessToken,
          refresh_token: hashParams.get("refresh_token") ?? "",
        });
        if (error) {
          setError(error.message);
          finish(false);
        } else if (data.session) {
          finish(true);
        } else {
          finish(false);
        }
        // Retire les jetons de l'URL.
        window.history.replaceState({}, "", "/reset-password");
        return;
      }

      if (code) {
        // Flux PKCE (?code=) : supabase-js gère l'échange, on attend juste.
        const { data, error } = await supabase.auth.exchangeCodeForSession(code);
        if (error) setError(error.message);
        finish(!!data.session);
        return;
      }

      // Ni token ni code : session déjà en place (accès direct à la page).
      const { data } = await supabase.auth.getSession();
      finish(!!data.session);
    };

    // Laisse d'abord supabase-js finir son initialisation (qui échoue sur le
    // hash implicite et vide la session) avant d'établir la session nous-mêmes.
    const t = setTimeout(establish, 600);

    return () => {
      mounted = false;
      clearTimeout(t);
      sub.subscription.unsubscribe();
    };
  }, []);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);

    if (password.length < 8) {
      setError("Le mot de passe doit contenir au moins 8 caractères.");
      return;
    }
    if (password !== confirm) {
      setError("Les deux mots de passe ne correspondent pas.");
      return;
    }

    setLoading(true);
    const { error: updateError } = await createClient().auth.updateUser({
      password,
    });
    setLoading(false);

    if (updateError) {
      setError(updateError.message);
      return;
    }

    // Après un changement de mot de passe, Supabase invalide la session :
    // on redirige proprement vers la page de connexion.
    await createClient().auth.signOut();
    router.push("/login?reset=done");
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
                  d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"
                />
              </svg>
            </div>
            <h1 className="text-3xl font-display italic text-ink tracking-wide">
              Nouveau mot de passe
            </h1>
            <div className="divider-wax mt-4 mb-3">
              <div className="divider-wax-dot" />
            </div>
            <p className="text-ink/50 text-sm">
              Accès personnel à l&apos;administration
            </p>
          </div>

          <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-8 seal-stamp">
            {!checked ? (
              <p className="text-center text-sm text-ink/50 py-8">
                Vérification du lien…
              </p>
            ) : !ready ? (
              <div className="text-center">
                <p className="text-sm text-ink/70 mb-1">
                  {error ?? "Lien invalide ou expiré."}
                </p>
                <p className="text-sm text-ink/50 mb-6">
                  Demande un nouveau lien de récupération, puis reviens ici.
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
                  <span className="font-medium text-ink/70">Nouveau mot de passe</span>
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
                  {loading ? "Enregistrement…" : "Mettre à jour le mot de passe"}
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
