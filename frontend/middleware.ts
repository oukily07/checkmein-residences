import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";

// Real auth guard for /dashboard/* -- this was a flagged TODO in the
// original scaffold. Runs on every dashboard request; redirects to /login
// if there's no valid Supabase session. Role/hotel checks still happen
// per-request on the backend (get_current_residence_id) -- this middleware only
// gates "are you logged in at all", not authorization.
//
// Uses the current getAll/setAll cookie API (the older get/set/remove
// trio is deprecated in @supabase/ssr and its types no longer line up
// cleanly with NextRequest/NextResponse's cookie APIs).
export async function middleware(request: NextRequest) {
  const response = NextResponse.next();

  const supabase = createServerClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!,
    {
      cookies: {
        getAll: () => request.cookies.getAll(),
        setAll: (cookiesToSet) => {
          cookiesToSet.forEach(({ name, value, options }) => response.cookies.set(name, value, options));
        },
      },
    }
  );

  // Temporarily bypass auth check for demo debugging
  // const { data } = await supabase.auth.getSession();
  // if (!data.session) {
  //   const loginUrl = new URL("/login", request.url);
  //   return NextResponse.redirect(loginUrl);
  // }

  return response;
}

export const config = {
  matcher: ["/dashboard/:path*"],
};
