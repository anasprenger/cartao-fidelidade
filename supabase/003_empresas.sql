-- Cada conta tem uma empresa, com marca, tamanho da cartela e prêmio próprios.
create table public.empresas (
  dona_id uuid primary key default auth.uid() references auth.users(id) on delete cascade,
  nome text not null check (char_length(nome) between 1 and 40),
  contato text not null default '' check (contato ~ '^([0-9]{12,13})?$'),
  endereco text not null default '' check (char_length(endereco) <= 120),
  cor text not null default '#8c2f4f' check (cor ~ '^#[0-9a-f]{6}$'),
  logo text not null default '' check (char_length(logo) <= 125000), -- PNG ou JPEG em base64
  total int not null default 8 check (total between 4 and 12),
  premio text not null default 'Desconto' check (char_length(premio) between 1 and 60)
);
alter table public.empresas enable row level security;
create policy dona on public.empresas to authenticated
  using (dona_id = (select auth.uid())) with check (dona_id = (select auth.uid()));
revoke all on public.empresas from anon, authenticated;
grant select, insert, update on public.empresas to authenticated;

alter table public.clientes drop constraint clientes_carimbos_check;
alter table public.clientes add constraint clientes_carimbos_check check (carimbos between 0 and 12);

create function public.meu_total() returns int
language sql stable set search_path = '' as $$
  select coalesce((select e.total from public.empresas e where e.dona_id = (select auth.uid())), 8)
$$;

create or replace function public.carimbar(p_cliente uuid) returns boolean
language plpgsql set search_path = '' as $$
begin
  update public.clientes set carimbos = carimbos + 1
    where id = p_cliente and carimbos < public.meu_total();
  if not found then return false; end if;
  insert into public.movimentos (cliente_id, tipo) values (p_cliente, 'carimbo');
  return true;
end $$;

create or replace function public.usar_desconto(p_cliente uuid) returns boolean
language plpgsql set search_path = '' as $$
begin
  update public.clientes set carimbos = 0
    where id = p_cliente and carimbos >= public.meu_total();
  if not found then return false; end if;
  insert into public.movimentos (cliente_id, tipo) values (p_cliente, 'desconto');
  return true;
end $$;

-- Pelo link do cartão aparecem o nome da cliente, os carimbos e os dados públicos da empresa.
drop function public.cartao_publico(text);
create function public.cartao_publico(p_codigo text) returns table (nome text, carimbos int, empresa jsonb)
language sql stable security definer set search_path = '' as $$
  select c.nome, c.carimbos, to_jsonb(e) - 'dona_id'
  from public.clientes c left join public.empresas e on e.dona_id = c.dona_id
  where c.codigo = p_codigo
$$;
revoke execute on function public.cartao_publico(text), public.meu_total() from public, anon, authenticated;
grant execute on function public.cartao_publico(text) to anon, authenticated;
grant execute on function public.meu_total() to authenticated;
