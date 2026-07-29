"use client";

import { createBrowserClient } from "@supabase/ssr";

// Anon key only — this is the browser client, safe to expose. It's what
// staff log in through (supabase.auth.signInWithPassword). The service
// role key lives only on the backend (app/core/supabase_client.py) and is
// never shipped to the client.
export function createClient() {
  return createBrowserClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!
  );
}
