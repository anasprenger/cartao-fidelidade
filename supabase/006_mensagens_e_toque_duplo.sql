-- Textos do WhatsApp editáveis (vazio = texto padrão) e proteção contra toque duplo no carimbo.
alter table public.empresas
  add column msg_cartao text not null default '' check (char_length(msg_cartao) <= 600),
  add column msg_lembrete text not null default '' check (char_length(msg_lembrete) <= 600);

alter table public.movimentos add column chave uuid, add constraint movimentos_chave_unica unique (dona_id, chave);

-- A mesma chave (o mesmo botão tocado duas vezes) só carimba uma vez: a repetição desfaz o update.
drop function public.carimbar(uuid);
create function public.carimbar(p_cliente uuid, p_chave uuid default null) returns boolean
language plpgsql set search_path = '' as $$
begin
  update public.clientes set carimbos = carimbos + 1
    where id = p_cliente and carimbos < public.meu_total();
  if not found then
    return p_chave is not null and exists (select 1 from public.movimentos where chave = p_chave);
  end if;
  insert into public.movimentos (cliente_id, tipo, chave) values (p_cliente, 'carimbo', p_chave);
  return true;
exception when unique_violation then
  return true;
end $$;
revoke execute on function public.carimbar(uuid, uuid) from public, anon, authenticated;
grant execute on function public.carimbar(uuid, uuid) to authenticated;

create or replace function public.cartao_publico(p_codigo text) returns table (nome text, carimbos int, empresa jsonb)
language sql stable security definer set search_path = '' as $$
  select c.nome, c.carimbos, to_jsonb(e) - array['dona_id', 'msg_cartao', 'msg_lembrete']
  from public.clientes c left join public.empresas e on e.dona_id = c.dona_id
  where c.codigo = p_codigo
$$;

create or replace function public.ver_carteira(p_carteira text)
returns table (codigo text, nome text, carimbos int, empresa jsonb)
language sql stable security definer set search_path = '' as $$
  select c.codigo, c.nome, c.carimbos, to_jsonb(e) - array['dona_id', 'msg_cartao', 'msg_lembrete']
  from public.carteiras w
  join public.carteira_cartoes g on g.carteira_id = w.id
  join public.clientes c on c.id = g.cliente_id
  left join public.empresas e on e.dona_id = c.dona_id
  where w.codigo_hash = encode(sha256(convert_to(p_carteira, 'UTF8')), 'hex')
  order by g.guardado_em
$$;
