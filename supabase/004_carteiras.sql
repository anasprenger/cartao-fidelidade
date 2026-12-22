-- Carteira sem login: um código secreto por aparelho junta os cartões de várias empresas.
-- O banco guarda só o hash do código, e as tabelas só são acessadas pelas funções abaixo.
create table public.carteiras (
  id uuid primary key default gen_random_uuid(),
  codigo_hash text not null unique,
  criada_em timestamptz not null default now()
);
create table public.carteira_cartoes (
  carteira_id uuid not null references public.carteiras(id) on delete cascade,
  cliente_id uuid not null references public.clientes(id) on delete cascade,
  guardado_em timestamptz not null default now(),
  primary key (carteira_id, cliente_id)
);
create index on public.carteira_cartoes (cliente_id);
alter table public.carteiras enable row level security;
alter table public.carteira_cartoes enable row level security;
revoke all on public.carteiras, public.carteira_cartoes from anon, authenticated;

-- Guarda o cartão na carteira do aparelho, criando a carteira se ainda não existir.
create function public.guardar_cartao(p_cartao text, p_carteira text) returns text
language plpgsql security definer set search_path = '' as $$
declare v_cliente uuid; v_carteira uuid; v_codigo text := p_carteira;
begin
  select id into v_cliente from public.clientes where codigo = p_cartao;
  if v_cliente is null then return null; end if;
  select id into v_carteira from public.carteiras
    where codigo_hash = encode(sha256(convert_to(p_carteira, 'UTF8')), 'hex');
  if v_carteira is null then
    v_codigo := replace(gen_random_uuid()::text, '-', '');
    insert into public.carteiras (codigo_hash)
      values (encode(sha256(convert_to(v_codigo, 'UTF8')), 'hex')) returning id into v_carteira;
  end if;
  if (select count(*) from public.carteira_cartoes where carteira_id = v_carteira) < 100 then
    insert into public.carteira_cartoes (carteira_id, cliente_id)
      values (v_carteira, v_cliente) on conflict do nothing;
  end if;
  return v_codigo;
end $$;

create function public.ver_carteira(p_carteira text)
returns table (codigo text, nome text, carimbos int, empresa jsonb)
language sql stable security definer set search_path = '' as $$
  select c.codigo, c.nome, c.carimbos, to_jsonb(e) - 'dona_id'
  from public.carteiras w
  join public.carteira_cartoes g on g.carteira_id = w.id
  join public.clientes c on c.id = g.cliente_id
  left join public.empresas e on e.dona_id = c.dona_id
  where w.codigo_hash = encode(sha256(convert_to(p_carteira, 'UTF8')), 'hex')
  order by g.guardado_em
$$;

create function public.tirar_cartao(p_carteira text, p_cartao text) returns void
language sql security definer set search_path = '' as $$
  delete from public.carteira_cartoes g using public.carteiras w, public.clientes c
  where g.carteira_id = w.id and g.cliente_id = c.id and c.codigo = p_cartao
    and w.codigo_hash = encode(sha256(convert_to(p_carteira, 'UTF8')), 'hex')
$$;

-- Troca de celular: leva os cartões do aparelho para a carteira aberta pelo link.
create function public.juntar_carteiras(p_de text, p_para text) returns boolean
language plpgsql security definer set search_path = '' as $$
declare v_para uuid;
begin
  select id into v_para from public.carteiras
    where codigo_hash = encode(sha256(convert_to(p_para, 'UTF8')), 'hex');
  if v_para is null then return false; end if;
  insert into public.carteira_cartoes (carteira_id, cliente_id)
    select v_para, g.cliente_id from public.carteira_cartoes g
    join public.carteiras w on w.id = g.carteira_id
    where w.codigo_hash = encode(sha256(convert_to(p_de, 'UTF8')), 'hex')
    limit 100
  on conflict do nothing;
  return true;
end $$;

revoke execute on function public.guardar_cartao(text, text), public.ver_carteira(text),
  public.tirar_cartao(text, text), public.juntar_carteiras(text, text) from public, anon, authenticated;
grant execute on function public.guardar_cartao(text, text), public.ver_carteira(text),
  public.tirar_cartao(text, text), public.juntar_carteiras(text, text) to anon;
