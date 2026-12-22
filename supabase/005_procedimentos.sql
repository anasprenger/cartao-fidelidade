-- Serviços da empresa. Cada um diz se dá carimbo ou não.
create table public.procedimentos (
  id uuid primary key default gen_random_uuid(),
  dona_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  nome text not null check (char_length(nome) between 1 and 60),
  minutos int not null default 60 check (minutos between 5 and 600),
  preco_centavos int check (preco_centavos between 0 and 10000000),
  da_carimbo boolean not null default true,
  unique (id, dona_id)
);
create index on public.procedimentos (dona_id);
alter table public.procedimentos enable row level security;
create policy dona on public.procedimentos to authenticated
  using (dona_id = (select auth.uid())) with check (dona_id = (select auth.uid()));
revoke all on public.procedimentos from anon, authenticated;
grant select, insert, update, delete on public.procedimentos to authenticated;

alter table public.agendamentos add column procedimento_id uuid;
alter table public.agendamentos add constraint agendamentos_procedimento_fkey
  foreign key (procedimento_id, dona_id) references public.procedimentos (id, dona_id)
  on delete set null (procedimento_id);
create index on public.agendamentos (procedimento_id, dona_id);

create or replace function public.atender(p_item uuid) returns text
language plpgsql set search_path = '' as $$
declare v_cliente uuid; v_proc uuid;
begin
  update public.agendamentos set atendido = true
    where id = p_item and not atendido returning cliente_id, procedimento_id into v_cliente, v_proc;
  if not found then return 'repetido'; end if;
  if exists (select 1 from public.procedimentos where id = v_proc and not da_carimbo) then return 'sem'; end if;
  if public.carimbar(v_cliente) then return 'ok'; end if;
  update public.agendamentos set atendido = false where id = p_item;
  return 'cheia';
end $$;
