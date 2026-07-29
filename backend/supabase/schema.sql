-- Run this once against your Supabase project (SQL Editor) AFTER Alembic
-- has created the app tables (hotels, rooms, staff_profiles, etc).
--
-- Covers what Alembic/SQLAlchemy can't: storage buckets, RLS policies, and
-- the auth.users -> staff_profiles sync trigger.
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
  ('hotel-logos', 'hotel-logos', true)
on conflict (id) do nothing;

-- ============================================================
-- 2. Storage RLS — service role bypasses RLS entirely (which is what the
--    backend uses for all uploads/signed URLs), so these policies only
--    matter if you ever let a client upload directly with the anon/user key.
--    Left restrictive by default: no public read/write except hotel-logos.
-- ============================================================
create policy "Public read for hotel logos"
  on storage.objects for select
  using (bucket_id = 'hotel-logos');

-- ============================================================
-- 3. auth.users -> staff_profiles sync
--    Runs on every new Supabase Auth signup/invite. Creates a placeholder
--    profile row with no hotel_id/role — a hotel_admin (via
--    POST /auth/staff/invite) or a manual update sets those. Without this
--    trigger, a user could authenticate successfully but get a 403 from
--    get_current_user() because no staff_profiles row exists yet.
-- ============================================================
create or replace function public.handle_new_staff_user()
returns trigger
language plpgsql
security definer set search_path = public
as $$
begin
  insert into public.staff_profiles (id, full_name, role, is_active, created_at, updated_at)
  values (
    new.id,
    coalesce(new.raw_user_meta_data->>'full_name', new.email),
    'reception_staff',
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
