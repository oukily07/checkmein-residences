-- Run this once against your Supabase project (SQL Editor) AFTER Alembic
-- has created the app tables (residences, rooms, users, etc).
--
-- Covers what Alembic/SQLAlchemy can't: storage buckets, RLS policies, and
-- the auth.users -> users sync trigger.
--
-- NOTE ON THE SUPABASE SQL EDITOR: multi-statement blocks (CREATE FUNCTION
-- + DO $$ together) have silently failed in this account's past projects
-- due to the editor's implicit transaction wrapping. Run the sections
-- below as SEPARATE executions (copy/paste one at a time) rather than the
-- whole file at once, to avoid a repeat of that.

-- ============================================================
-- 1. Storage buckets
-- ============================================================
insert into storage.buckets (id, name, public)
values
  ('identity-documents', 'identity-documents', false),
  ('signatures', 'signatures', false),
  ('residence-logos', 'residence-logos', true)
on conflict (id) do nothing;

-- ============================================================
-- 2. Storage RLS — service role bypasses RLS entirely (which is what the
--    backend uses for all uploads/signed URLs), so these policies only
--    matter if you ever let a client upload directly with the anon/user key.
--    Left restrictive by default: no public read/write except residence-logos.
-- ============================================================
create policy "Public read for residence logos"
  on storage.objects for select
  using (bucket_id = 'residence-logos');

-- ============================================================
-- 3. auth.users -> users sync
--    Safety net for a direct Supabase Auth signup: pre-creates the app-side
--    profile row (the `users` table) so get_current_user() doesn't 403. The
--    invite flows (POST /residences admin invite, POST /super/residences)
--    already create this row themselves via the service role, so this trigger
--    normally never fires. `hashed_password` is a placeholder — the real one
--    lives in auth.users and is never verified app-side.
-- ============================================================
create or replace function public.handle_new_staff_user()
returns trigger
language plpgsql
security definer set search_path = public
as $$
begin
  insert into public.users (id, email, hashed_password, full_name, role, is_active, created_at, updated_at)
  values (
    new.id,
    new.email,
    'supabase-auth',
    coalesce(new.raw_user_meta_data->>'full_name', new.email),
    'staff',
    true,
    now(),
    now()
  )
  on conflict (id) do nothing;
  return new;
end;
$$;

-- Run this as its own execution, after the function above has committed:
drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_staff_user();
