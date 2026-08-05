"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { createClient } from "@/lib/supabase";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [resetDone, setResetDone] = useState(false);
  const [accountCreated, setAccountCreated] = useState(false);

  // Bandeaux de confirmation après un changement de mot de passe
  // (/reset-password?reset=done) ou une activation de compte
  // (/accept-invite → /login?account=created).
  useEffect(() => {
    const qs = window.location.search;
    if (qs.includes("reset=done")) setResetDone(true);
    if (qs.includes("account=created")) setAccountCreated(true);
    if (qs.includes("reset=done") || qs.includes("account=created")) {
      // Retire le paramètre sans recharger, pour ne pas re-afficher le
      // bandeau après une erreur de connexion.
      window.history.replaceState({}, "", "/login");
    }
  }, []);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);

    const supabase = createClient();
    const { error: authError } = await supabase.auth.signInWithPassword({
      email,
      password,
    });

    if (authError) {
      setError(authError.message);
      setLoading(false);
      return;
    }

    router.push("/dashboard");
    router.refresh();
  }

  return (
    <main className="min-h-screen flex flex-col" style={{ backgroundColor: "#F7F4EE" }}>
      {/* Wax seal decorative bar */}
      <div className="h-1 bg-seal-gradient opacity-80" />

      <div className="flex-1 flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm animate-reveal">
          {/* Brand header */}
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
                  d="M2.25 21h19.5m-18-18v18m10.5-18v18m6-13.5V21M6.75 6.75h.75m-.75 3h.75m-.75 3h.75m3-6h.75m-.75 3h.75m-.75 3h.75M6.75 21v-3.375c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21M3 3h12m-.75 4.5H21m-3.75 3.75h.008v.008h-.008v-.008zm0 3h.008v.008h-.008v-.008zm0 3h.008v.008h-.008v-.008z"
                />
              </svg>
            </div>
            <h1 className="text-3xl font-display italic text-ink tracking-wide">
              CheckMeIn Résidences
            </h1>
            <div className="divider-wax mt-4 mb-3">
              <div className="divider-wax-dot" />
            </div>
            <p className="text-ink/50 text-sm">
              Accès personnel à l&apos;administration
            </p>
          </div>

          {/* Login card */}
          <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-8 seal-stamp">
            <form onSubmit={handleSubmit} className="flex flex-col gap-5">
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="font-medium text-ink/70">Email</span>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="vous@residence.com"
                  className="border border-stone/80 rounded-seal-sm px-4 py-3 bg-linen focus:border-ink/30 focus:ring-2 focus:ring-ink/10 transition-all"
                />
              </label>

              <label className="flex flex-col gap-1.5 text-sm">
                <span className="font-medium text-ink/70">Mot de passe</span>
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="border border-stone/80 rounded-seal-sm px-4 py-3 bg-linen focus:border-ink/30 focus:ring-2 focus:ring-ink/10 transition-all"
                />
              </label>

              {resetDone && (
                <div className="flex items-center gap-2.5 text-sm bg-emerald-50 rounded-seal-sm px-4 py-3 border border-emerald-200">
                  <svg
                    className="w-5 h-5 shrink-0 text-emerald-600"
                    fill="none"
                    viewBox="0 0 24 24"
                    stroke="currentColor"
                    strokeWidth={1.5}
                  >
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
                    />
                  </svg>
                  <span className="text-emerald-800">
                    Mot de passe mis à jour. Connecte-toi avec ton nouveau mot de passe.
                  </span>
                </div>
              )}

              {accountCreated && (
                <div className="flex items-center gap-2.5 text-sm bg-emerald-50 rounded-seal-sm px-4 py-3 border border-emerald-200">
                  <svg
                    className="w-5 h-5 shrink-0 text-emerald-600"
                    fill="none"
                    viewBox="0 0 24 24"
                    stroke="currentColor"
                    strokeWidth={1.5}
                  >
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
                    />
                  </svg>
                  <span className="text-emerald-800">
                    Compte activé. Connecte-toi avec ton nouveau mot de passe.
                  </span>
                </div>
              )}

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
                {loading ? (
                  <span className="flex items-center justify-center gap-2">
                    <svg
                      className="w-4 h-4 animate-spin"
                      fill="none"
                      viewBox="0 0 24 24"
                    >
                      <circle
                        className="opacity-25"
                        cx="12"
                        cy="12"
                        r="10"
                        stroke="currentColor"
                        strokeWidth="4"
                      />
                      <path
                        className="opacity-75"
                        fill="currentColor"
                        d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
                      />
                    </svg>
                    Connexion...
                  </span>
                ) : (
                  "Se connecter"
                )}
              </button>
            </form>
          </div>

          {/* Footer */}
          <p className="text-center text-xs text-ink/30 mt-8">
            <span className="font-display italic text-ink/30 tracking-wide">CheckMeIn Résidences</span> &copy; {new Date().getFullYear()}
          </p>
        </div>
      </div>
    </main>
  );
}
