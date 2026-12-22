# Cartão fidelidade

Sistema para pequenos negócios trocarem o cartãozinho de papel por um cartão digital com a própria marca, com agenda no mesmo painel.

- **Marca da empresa:** nome, logo, cor extraída da imagem, tamanho da cartela e prêmio.
- **Procedimentos:** duração, preço e se dá carimbo ou não.
- **Acesso por convite:** link de uso único, válido por 7 dias.
- **Painel com login:** clientes, carimbos, prêmio e agenda.
- **Cartão da cliente:** uma página própria, aberta por um link enviado pelo WhatsApp.
- **Carteira sem login:** junta no celular da cliente os cartões de todas as empresas.
- **Lembrete:** abre o WhatsApp com a mensagem pronta. Nada é enviado sozinho.

## Tecnologias

Python (FastAPI e Jinja2), Supabase (PostgreSQL, login e Row Level Security), Vercel e pytest.

## Como está organizado

| Arquivo | O que faz |
| --- | --- |
| `main.py` | Rotas do painel e do cartão |
| `banco.py` | Conversa com o Supabase |
| `marca.py` | Cores com contraste e validação do logo |
| `mensagens.py` | Textos do WhatsApp |
| `templates/` | Telas em HTML |
| `supabase/` | Tabelas, permissões, funções e convites |
| `tests/` | Testes das rotas |

## Segurança

- Cada profissional só enxerga as próprias clientes, regra aplicada no banco pelo RLS.
- O link do cartão usa um código aleatório e mostra só o nome, os carimbos e os dados públicos da empresa.
- A carteira usa um código secreto por aparelho, e uma empresa não sabe quais outros cartões a cliente tem.
- A chave que aparece em `banco.py` é a pública do Supabase. Nenhuma chave secreta é usada.

## Rodar no computador

```
pip install -r requirements.txt pytest
uvicorn main:app --reload
pytest
```

O login guarda cookies seguros, por isso no computador use `http://localhost:8000`.

## Próximos passos

Google Wallet, cadastro aberto com confirmação de e-mail e validade dos carimbos.
