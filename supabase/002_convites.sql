-- Acesso ao painel só por convite de uso único. O banco guarda apenas o hash do código.
create table public.convites (
  codigo_hash text primary key,
  expira_em timestamptz not null default now() + interval '7 days',
  usado_em timestamptz
);
alter table public.convites enable row level security;
revoke all on public.convites from anon, authenticated;

create function public.aceitar_convite(p_codigo text, p_email text, p_senha text) returns text
language plpgsql security definer set search_path = '' as $$
declare v_id uuid := gen_random_uuid(); v_email text := lower(trim(p_email));
begin
  if p_email is null or p_senha is null or char_length(p_senha) < 8 or octet_length(p_senha) > 72
     or char_length(v_email) > 200 or v_email !~ '^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$' then
    return 'dados';
  end if;
  update public.convites set usado_em = now()
    where codigo_hash = encode(sha256(convert_to(p_codigo, 'UTF8')), 'hex')
      and usado_em is null and expira_em > now();
  if not found then return 'convite'; end if;
  if exists (select 1 from auth.users where email = v_email) then
    update public.convites set usado_em = null
      where codigo_hash = encode(sha256(convert_to(p_codigo, 'UTF8')), 'hex');
    return 'email';
  end if;
  insert into auth.users (instance_id, id, aud, role, email, encrypted_password, email_confirmed_at,
    raw_app_meta_data, raw_user_meta_data, created_at, updated_at,
    confirmation_token, recovery_token, email_change, email_change_token_new)
  values ('00000000-0000-0000-0000-000000000000', v_id, 'authenticated', 'authenticated', v_email,
    extensions.crypt(p_senha, extensions.gen_salt('bf', 10)), now(),
    '{"provider":"email","providers":["email"]}', '{}', now(), now(), '', '', '', '');
  insert into auth.identities (id, user_id, provider_id, provider, identity_data, created_at, updated_at)
  values (gen_random_uuid(), v_id, v_id::text, 'email',
    jsonb_build_object('sub', v_id::text, 'email', v_email, 'email_verified', true), now(), now());
  return 'ok';
end $$;
revoke execute on function public.aceitar_convite(text, text, text) from public, anon, authenticated;
grant execute on function public.aceitar_convite(text, text, text) to anon;
