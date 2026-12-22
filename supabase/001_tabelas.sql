-- Cada linha pertence a uma dona (a profissional logada). O RLS impede ver dados de outra.
create table public.clientes (
  id uuid primary key default gen_random_uuid(),
  dona_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  nome text not null check (char_length(nome) between 1 and 60),
  telefone text not null default '' check (telefone ~ '^([0-9]{12,13})?$'),
  -- O link do cartão usa este código aleatório, nunca o id.
  codigo text not null unique default replace(gen_random_uuid()::text, '-', ''),
  carimbos int not null default 0 check (carimbos between 0 and 8),
  criado_em timestamptz not null default now(),
  unique (id, dona_id)
);
create index on public.clientes (dona_id);

create table public.agendamentos (
  id uuid primary key default gen_random_uuid(),
  dona_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  cliente_id uuid not null,
  horario timestamp not null, -- hora de Brasília, como na agenda de papel
  atendido boolean not null default false,
  foreign key (cliente_id, dona_id) references public.clientes (id, dona_id) on delete cascade,
  unique (dona_id, horario)
);
create index on public.agendamentos (cliente_id, dona_id);

create table public.movimentos (
  id bigint generated always as identity primary key,
  dona_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  cliente_id uuid not null,
  tipo text not null check (tipo in ('carimbo', 'desconto')),
  quando timestamptz not null default now(),
  foreign key (cliente_id, dona_id) references public.clientes (id, dona_id) on delete cascade
);
create index on public.movimentos (dona_id);
create index on public.movimentos (cliente_id, dona_id);

alter table public.clientes enable row level security;
alter table public.agendamentos enable row level security;
alter table public.movimentos enable row level security;
create policy dona on public.clientes to authenticated
  using (dona_id = (select auth.uid())) with check (dona_id = (select auth.uid()));
create policy dona on public.agendamentos to authenticated
  using (dona_id = (select auth.uid())) with check (dona_id = (select auth.uid()));
create policy dona on public.movimentos to authenticated
  using (dona_id = (select auth.uid())) with check (dona_id = (select auth.uid()));

revoke all on public.clientes, public.agendamentos, public.movimentos from anon, authenticated;
grant select, insert, update, delete on public.clientes, public.agendamentos to authenticated;
grant select, insert on public.movimentos to authenticated;

-- Soma 1 só se couber: dois toques seguidos não passam de 8.
create function public.carimbar(p_cliente uuid) returns boolean
language plpgsql set search_path = '' as $$
begin
  update public.clientes set carimbos = carimbos + 1 where id = p_cliente and carimbos < 8;
  if not found then return false; end if;
  insert into public.movimentos (cliente_id, tipo) values (p_cliente, 'carimbo');
  return true;
end $$;

create function public.usar_desconto(p_cliente uuid) returns boolean
language plpgsql set search_path = '' as $$
begin
  update public.clientes set carimbos = 0 where id = p_cliente and carimbos = 8;
  if not found then return false; end if;
  insert into public.movimentos (cliente_id, tipo) values (p_cliente, 'desconto');
  return true;
end $$;

-- Marca como atendida e carimba junto. Repetir o toque não dá carimbo em dobro.
create function public.atender(p_item uuid) returns text
language plpgsql set search_path = '' as $$
declare v_cliente uuid;
begin
  update public.agendamentos set atendido = true
    where id = p_item and not atendido returning cliente_id into v_cliente;
  if not found then return 'repetido'; end if;
  if public.carimbar(v_cliente) then return 'ok'; end if;
  update public.agendamentos set atendido = false where id = p_item;
  return 'cheia';
end $$;

-- Única consulta aberta sem login: nome e carimbos de quem tem o link.
create function public.cartao_publico(p_codigo text) returns table (nome text, carimbos int)
language sql stable security definer set search_path = '' as $$
  select c.nome, c.carimbos from public.clientes c where c.codigo = p_codigo
$$;

revoke execute on function public.carimbar(uuid), public.usar_desconto(uuid), public.atender(uuid),
  public.cartao_publico(text) from public, anon, authenticated;
grant execute on function public.carimbar(uuid), public.usar_desconto(uuid), public.atender(uuid) to authenticated;
grant execute on function public.cartao_publico(text) to anon, authenticated;
