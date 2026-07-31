"use client";

export default function Error({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <main className="min-h-screen bg-stone flex items-center justify-center px-6">
      <div className="text-center max-w-sm animate-reveal">
        <div className="w-24 h-24 mx-auto mb-6 rounded-full bg-clay-mist flex items-center justify-center">
          <svg aria-hidden="true" className="w-12 h-12 text-clay" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
          </svg>
        </div>
        <h2 className="text-xl font-display text-ink">Une erreur est survenue</h2>
        <p className="text-sm text-ink/50 mt-1.5 mb-6">Quelque chose s&apos;est mal passé. Essaie de rafraîchir.</p>
        <button
          onClick={reset}
          className="bg-brass hover:bg-brass-dark text-linen font-medium px-6 py-2.5 rounded-seal text-sm transition-all shadow-button active:scale-[0.98]"
        >
          Réessayer
        </button>
      </div>
    </main>
  );
}
