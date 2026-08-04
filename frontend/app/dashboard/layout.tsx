"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, usePathname } from "next/navigation";
import { createClient } from "@/lib/supabase";
import { api } from "@/lib/api";
import { DashboardSidebarContext } from "@/lib/dashboard-nav";
import { clsx } from "clsx";

type NavItem = {
  label: string;
  href: string;
  /** Vue interne de la page /dashboard (/?view=…) */
  view?: string;
  adminOnly: boolean;
  superOnly?: boolean;
  icon: React.ReactNode;
};

const NAV: NavItem[] = [
  {
    label: "Nouveau client",
    href: "/dashboard",
    view: "nouveau-client",
    adminOnly: false,
    icon: (
      <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
        <path strokeLinecap="round" strokeLinejoin="round" d="M12 4.5v15m7.5-7.5h-15" />
      </svg>
    ),
  },
  {
    label: "Réservations",
    href: "/dashboard",
    view: "reservations",
    adminOnly: false,
    icon: (
      <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
        <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
  },
  {
    label: "Appartements",
    href: "/dashboard",
    view: "appartements",
    adminOnly: false,
    icon: (
      <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
        <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 21h19.5m-18-18v18m10.5-18v18m6-13.5V21M6.75 6.75h.75m-.75 3h.75m-.75 3h.75m3-6h.75m-.75 3h.75m-.75 3h.75M6.75 21v-3.375c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21" />
      </svg>
    ),
  },
  {
    label: "Paramètres",
    href: "/dashboard/settings",
    adminOnly: true,
    icon: (
      <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
        <path strokeLinecap="round" strokeLinejoin="round" d="M9.594 3.94c.09-.542.56-.94 1.11-.94h2.593c.55 0 1.02.398 1.11.94l.213 1.281c.063.374.313.686.645.87.074.04.147.083.22.127.324.196.72.257 1.075.124l1.217-.456a1.125 1.125 0 011.37.49l1.296 2.247a1.125 1.125 0 01-.26 1.431l-1.003.827c-.293.24-.438.613-.431.992a6.759 6.759 0 010 .255c-.007.378.138.75.43.99l1.005.828c.424.35.534.954.26 1.43l-1.298 2.247a1.125 1.125 0 01-1.369.491l-1.217-.456c-.355-.133-.75-.072-1.076.124a6.57 6.57 0 01-.22.128c-.331.183-.581.495-.644.869l-.213 1.28c-.09.543-.56.941-1.11.941h-2.594c-.55 0-1.02-.398-1.11-.94l-.213-1.281c-.062-.374-.312-.686-.644-.87a6.52 6.52 0 01-.22-.127c-.325-.196-.72-.257-1.076-.124l-1.217.456a1.125 1.125 0 01-1.369-.49l-1.297-2.247a1.125 1.125 0 01.26-1.431l1.004-.827c.292-.24.437-.613.43-.992a6.932 6.932 0 010-.255c.007-.378-.138-.75-.43-.99l-1.004-.828a1.125 1.125 0 01-.26-1.43l1.297-2.247a1.125 1.125 0 011.37-.491l1.216.456c.356.133.751.072 1.076-.124.072-.044.146-.087.22-.128.332-.183.582-.495.644-.869l.214-1.281z" />
        <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
      </svg>
    ),
  },
  {
    label: "Super Admin",
    href: "/dashboard/super",
    adminOnly: true,
    superOnly: true,
    icon: (
      <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
        <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75m-3-7.036A11.959 11.959 0 013.598 6 11.99 11.99 0 003 9.749c0 5.592 3.824 10.29 9 11.623 5.176-1.332 9-6.03 9-11.622 0-1.31-.21-2.571-.598-3.751h-.152c-3.196 0-6.1-1.248-8.25-3.285z" />
      </svg>
    ),
  },
];

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [role, setRole] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [activeView, setActiveView] = useState<string | null>(null);
  const [mounted, setMounted] = useState(false);
  const isAdmin = role === "admin" || role === "super_admin";
  const isSuper = role === "super_admin";

  useEffect(() => {
    setMounted(true);
    api
      .me()
      .then((user) => setRole(user.role))
      .catch(() => {});
  }, []);

  async function handleSignOut() {
    const supabase = createClient();
    await supabase.auth.signOut();
    router.push("/login");
    router.refresh();
  }

  const visibleNav = NAV.filter((item) => {
    // Super admin : seul l'écran Super Admin est utilisable (pas de residence_id).
    // Les vues hôte (Nouveau client / Réservations / Appartements / Paramètres)
    // appartiennent à l'admin d'une résidence — on les masque pour éviter une
    // boucle de redirection /dashboard → /dashboard/super.
    if (isSuper) return item.superOnly;
    if (item.superOnly) return false;
    if (item.adminOnly) return isAdmin;
    return true;
  });

  const isActive = (item: NavItem) => {
    // Élément lié à une vue interne de /dashboard → actif selon la vue courante
    if (item.view) {
      return pathname === "/dashboard" && activeView === item.view;
    }
    return pathname === item.href;
  };

  // Les vues internes de /dashboard vivent dans le query param ?view=.
  // « Nouveau client » est la valeur par défaut → URL propre sans paramètre.
  const navHref = (item: NavItem) =>
    item.view && item.view !== "nouveau-client"
      ? `${item.href}?view=${item.view}`
      : item.href;

  // La page /dashboard a son propre header (avec le sélecteur de résidence) ;
  // on masque la barre mobile du layout sur cette route pour éviter la double barre.
  const showLayoutMobileBar = pathname !== "/dashboard";

  return (
    <div className="min-h-screen bg-stone flex">
      {/* Mobile overlay */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 bg-ink/20 backdrop-blur-sm z-20 lg:hidden animate-fade-in"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Sidebar — design clair CheckMeIn Résidences */}
      <aside
        className={clsx(
          "fixed lg:static inset-y-0 left-0 z-30 w-64 bg-white border-r border-stone/60",
          "transform transition-all duration-300 ease-out",
          sidebarOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0",
          "flex flex-col"
        )}
      >
        {/* Logo */}
        <div className="px-5 pt-6 pb-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-seal-sm bg-brass/15 flex items-center justify-center">
              <svg aria-hidden="true" className="w-5 h-5 text-brass" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 21h19.5m-18-18v18m10.5-18v18m6-13.5V21M6.75 6.75h.75m-.75 3h.75m-.75 3h.75m3-6h.75m-.75 3h.75m-.75 3h.75M6.75 21v-3.375c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21" />
              </svg>
            </div>
            <span className="text-ink font-display italic tracking-wide text-base leading-snug">CheckMeIn Résidences</span>
          </div>
        </div>

        {/* Divider */}
        <div className="mx-5 h-px bg-stone/60" />

        {/* Nav items */}
        <nav className="flex-1 p-3 space-y-0.5 overflow-y-auto mt-2">
          {visibleNav.map((item) => (
            <Link
              key={item.href + (item.view ?? "")}
              href={navHref(item)}
              onClick={() => setSidebarOpen(false)}
              className={clsx(
                "flex items-center gap-3 px-3 py-2.5 rounded-full text-sm font-medium",
                "transition-all duration-150",
                isActive(item)
                  ? "bg-ink text-white"
                  : "text-ink/50 hover:text-ink hover:bg-stone/60"
              )}
            >
              <span className={isActive(item) ? "text-white/70" : "text-ink/25"}>
                {item.icon}
              </span>
              <span>{item.label}</span>
            </Link>
          ))}
        </nav>

        {/* Sign out */}
        <div className="p-3 border-t border-stone/60">
          <button
            onClick={handleSignOut}
            className="flex items-center gap-3 w-full px-3 py-2.5 rounded-full text-sm text-ink/40 hover:text-ink hover:bg-stone/60 transition-all"
          >
            <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M15.75 9V5.25A2.25 2.25 0 0013.5 3h-6a2.25 2.25 0 00-2.25 2.25v13.5A2.25 2.25 0 007.5 21h6a2.25 2.25 0 002.25-2.25V15m3 0l3-3m0 0l-3-3m3 3H9"
              />
            </svg>
            Déconnexion
          </button>
        </div>
      </aside>

      {/* Main */}
      <div className="flex-1 flex flex-col min-h-screen" style={{ backgroundColor: "#F7F4EE" }}>
        {/* Top bar (mobile) — masquée sur /dashboard où la page a son propre header */}
        {showLayoutMobileBar && (
          <div className="sticky top-0 z-10 lg:hidden bg-[#F7F4EE]/80 backdrop-blur-xl border-b border-stone/60">
            <div className="flex items-center justify-between px-4 h-14">
              <button
                onClick={() => setSidebarOpen(true)}
                className="w-9 h-9 rounded-full flex items-center justify-center text-ink/50 hover:text-ink hover:bg-stone/60 transition-all"
                aria-label="Ouvrir le menu"
              >
                <svg aria-hidden="true" className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M3.75 6.75h16.5M3.75 12h16.5m-16.5 5.25h16.5" />
                </svg>
              </button>
              <span className="font-display italic text-base text-ink tracking-wide select-none">CheckMeIn Résidences</span>
              <div className="w-9" />
            </div>
          </div>
        )}

        {/* Content */}
        <main
          className={clsx(
            "flex-1 w-full mx-auto",
            mounted && "animate-fade-in"
          )}
        >
          <DashboardSidebarContext.Provider value={{ open: sidebarOpen, setOpen: setSidebarOpen, activeView, setActiveView }}>
            {children}
          </DashboardSidebarContext.Provider>
        </main>
      </div>
    </div>
  );
}
