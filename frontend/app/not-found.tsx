import Link from "next/link";

export default function NotFound() {
  return (
    <main className="min-h-screen bg-stone flex items-center justify-center px-6">
      <div className="text-center max-w-sm">
        <h1 className="text-8xl font-display italic text-brass/20 select-none">404</h1>
        <h2 className="text-xl font-display text-ink -mt-3">Page introuvable</h2>
        <p className="text-sm text-ink/50 mt-1.5 mb-6">
          La page que tu cherches n&apos;existe pas.
        </p>
        <Link
          href="/"
          className="inline-flex items-center gap-2 bg-brass hover:bg-brass-dark text-linen font-medium px-6 py-2.5 rounded-seal text-sm transition-all shadow-button active:scale-[0.98]"
        >
          <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M9 15L3 9m0 0l6-6M3 9h12a6 6 0 010 12h-3" />
          </svg>
          Retour à l&apos;accueil
        </Link>
      </div>
    </main>
  );
}
