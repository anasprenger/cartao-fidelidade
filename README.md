# Cartão fidelidade

Sistema para uma manicure trocar o cartãozinho de papel por um cartão digital, com agenda no mesmo painel.

- **Acesso por convite:** link de uso único, válido por 7 dias.
- **Painel com login:** clientes, carimbos, desconto e agenda.
- **Cartão da cliente:** uma página própria, aberta por um link enviado pelo WhatsApp.
- **Lembrete:** abre o WhatsApp com a mensagem pronta. Nada é enviado sozinho.

## Tecnologias

Python (FastAPI e Jinja2), Supabase (PostgreSQL, login e Row Level Security), Vercel e pytest.

## Como está organizado

| Arquivo | O que faz |
| --- | --- |
| `main.py` | Rotas do painel e do cartão |
| `banco.py` | Conversa com o Supabase |
| `templates/` | Telas em HTML |
| `supabase/` | Tabelas, permissões, funções e convites |
| `tests/` | Testes das rotas |

## Segurança

- Cada profissional só enxerga as próprias clientes, regra aplicada no banco pelo RLS.
- O link do cartão usa um código aleatório e mostra só o nome e os carimbos.
- A chave que aparece em `banco.py` é a pública do Supabase. Nenhuma chave secreta é usada.

## Rodar no computador

```
pip install -r requirements.txt pytest
uvicorn main:app --reload
pytest
```

O login guarda cookies seguros, por isso no computador use `http://localhost:8000`.

## Próximos passos

Google Wallet e validade dos carimbos.
