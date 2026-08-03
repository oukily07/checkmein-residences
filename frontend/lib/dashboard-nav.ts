"use client";

import { createContext, useContext } from "react";

/**
 * État partagé entre le layout du dashboard (qui possède la sidebar)
 * et la page /dashboard (qui a son propre header mobile et pilote la vue
 * active affichée dans la sidebar).
 */
export interface DashboardSidebarState {
  open: boolean;
  setOpen: (v: boolean) => void;
  /** Vue interne actuelle de /dashboard (nouveau-client, reservations, …) */
  activeView: string | null;
  setActiveView: (v: string | null) => void;
}

export const DashboardSidebarContext = createContext<DashboardSidebarState>({
  open: false,
  setOpen: () => {},
  activeView: null,
  setActiveView: () => {},
});

export function useDashboardSidebar() {
  return useContext(DashboardSidebarContext);
}
