"""Testes das rotas com um Supabase de mentira, sem internet."""
import base64
import json
import re
import sys
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))
import banco
import main
import marca
import mensagens

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\nteste").decode()
EMPRESA = {"nome": "Café <Bom>", "contato": "5551911112222", "endereco": "Rua A, 1", "cor": "#ffe08a",
           "logo": PNG, "total": 8, "premio": "Café grátis"}
ID = "11111111-1111-4111-8111-111111111111"


@pytest.fixture
def pedidos(monkeypatch):
    lista = []

    def responder(r: httpx.Request):
        lista.append(r)
        corpo = json.loads(r.content) if r.content else {}
        caminho = r.url.path
        if caminho == "/auth/v1/token":
            if corpo.get("password") == "certa123" or corpo.get("refresh_token") == "r1":
                return httpx.Response(200, json={"access_token": "novo", "refresh_token": "r2", "expires_in": 3600})
            return httpx.Response(400, json={"error_code": "invalid_credentials"})
        if caminho.endswith("aceitar_convite"):
            return httpx.Response(200, json="ok" if corpo["p_codigo"] == "bom" else "convite")
        if caminho.endswith("cartao_publico"):
            return httpx.Response(200, json=[{"nome": "<b>Ana</b>", "carimbos": 7, "empresa": EMPRESA}] if corpo["p_codigo"] == "abc" else [])
        if r.headers.get("authorization") == "Bearer vencido":
            return httpx.Response(401, json={})
        if caminho.endswith("/empresas") and r.method == "GET":
            return httpx.Response(200, json=[] if r.headers["authorization"] == "Bearer nova" else [EMPRESA])
        if caminho.endswith("/atender"):
            return httpx.Response(200, json="cheia")
        if caminho.endswith("guardar_cartao"):
            return httpx.Response(200, json=(corpo["p_carteira"] or "w1") if corpo["p_cartao"] == "abc" else None)
        if caminho.endswith("ver_carteira"):
            outro = {"codigo": "def", "nome": "Ana", "carimbos": 9, "empresa": None}
            return httpx.Response(200, json=[{"codigo": "abc", "nome": "Ana", "carimbos": 3, "empresa": EMPRESA}, outro]
                                  if corpo["p_carteira"] == "w1" else [])
        if caminho.endswith("juntar_carteiras"):
            return httpx.Response(200, json=corpo["p_para"] == "w1")
        if caminho.endswith("tirar_cartao"):
            return httpx.Response(204)
        if "/rpc/" in caminho:
            return httpx.Response(200, json=True)
        if r.method == "POST":
            return httpx.Response(409 if "horario" in corpo else 201, json=None)
        if caminho.endswith("/clientes"):
            return httpx.Response(200, json=[{"id": ID, "nome": "Ana", "telefone": "5551999999999", "codigo": "abc", "carimbos": 8}])
        if caminho.endswith("/procedimentos"):
            return httpx.Response(200, json=[{"id": ID, "nome": "Esmaltação", "minutos": 45, "preco_centavos": 4550, "da_carimbo": False}])
        if caminho.endswith("/movimentos"):
            return httpx.Response(200, json=[{"tipo": "carimbo", "quando": "2026-12-22T04:58:00.1234+00:00"}])
        return httpx.Response(200, json=[{"id": ID, "horario": "2030-01-02T14:00:00", "atendido": False,
                                          "clientes": {"id": ID, "nome": "Ana", "telefone": "5551999999999"},
                                          "procedimentos": {"nome": "Esmaltação"}}])

    monkeypatch.setattr(banco, "http", httpx.Client(base_url="https://x", transport=httpx.MockTransport(responder)))
    return lista


@pytest.fixture
def web(pedidos):
    return TestClient(main.app, base_url="https://teste", follow_redirects=False)


def test_painel_exige_login(web, pedidos):
    for r in (web.get("/empresa"), web.post("/clientes", data={"nome": "X"}), web.post(f"/clientes/{ID}/excluir")):
        assert r.status_code == 303 and r.headers["location"] == "/entrar"
    assert pedidos == []


def test_login_guarda_cookies_protegidos(web):
    assert web.post("/entrar", data={"email": "a@a.com", "senha": "errada"}).status_code == 401
    r = web.post("/entrar", data={"email": "a@a.com", "senha": "certa123"})
    assert r.headers["location"] == "/"
    for c in r.headers.get_list("set-cookie"):
        assert "HttpOnly" in c and "Secure" in c


def test_renova_sessao_e_recusa_vencida(web):
    web.cookies.set("renovar", "r1")
    r = web.get("/")
    assert r.status_code == 200 and "acesso=novo" in r.headers["set-cookie"]
    web.cookies.clear()
    web.cookies.set("acesso", "vencido")
    assert web.get("/").headers["location"] == "/entrar"


def test_painel_e_acoes(web, pedidos):
    web.cookies.set("acesso", "ok")
    html = web.get("/").text
    assert "1</b>cliente" in html and "prêmio liberado" in html and "Esmaltação" in html
    html = web.get("/agenda").text
    assert "Qua, 02/01" in html and "14:00" in html and "wa.me/5551999999999" in html and "Esmaltação" in html
    assert "Nenhum horário nesse dia" in web.get(f"/agenda?dia={main.agora():%Y-%m-%d}").text
    assert "Prêmio liberado" in web.get("/clientes").text
    assert "https%3A//teste/cartao/abc" in web.get(f"/clientes/{ID}").text
    web.post("/clientes", data={"nome": " Bia ", "telefone": "(51) 98888-7777"})
    corpo = json.loads(pedidos[-1].content)
    assert corpo.pop("id") and corpo == {"nome": "Bia", "telefone": "5551988887777"}
    assert "Confira" in web.post("/clientes", data={"nome": "Bia", "telefone": "123"}).headers["location"]
    amanha = (main.agora() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    r = web.post("/agenda", data={"cliente_id": ID, "horario": amanha})
    assert "existe" in r.headers["location"]
    assert "passou" in web.post("/agenda", data={"cliente_id": ID, "horario": "2020-01-01T10:00"}).headers["location"]
    assert "completa" in web.post(f"/agenda/{ID}/atendida").headers["location"]


def test_cartao_publico(web, pedidos):
    r = web.get("/cartao/abc")
    assert "Falta 1 carimbo" in r.text and "<b>Ana" not in r.text
    assert "authorization" not in pedidos[-1].headers
    assert web.get("/cartao/outro").status_code == 404


def test_convite(web):
    dados = {"email": "ana@teste.com", "senha": "certa123"}
    assert web.get("/convite/bom").status_code == 200
    assert "usado ou venceu" in web.post("/convite/ruim", data=dados).text
    r = web.post("/convite/bom", data=dados)
    assert r.headers["location"] == "/" and "acesso=novo" in r.headers["set-cookie"]


def test_editar_cliente(web, pedidos):
    assert web.post(f"/clientes/{ID}/editar", data={"nome": "X"}).headers["location"] == "/entrar"
    web.cookies.set("acesso", "ok")
    assert "Editar dados" in web.get(f"/clientes/{ID}").text
    r = web.post(f"/clientes/{ID}/editar", data={"nome": "Ana", "telefone": "51 97777-6666"})
    assert "atualizados" in r.headers["location"]
    assert pedidos[-1].method == "PATCH" and pedidos[-1].url.params["id"] == f"eq.{ID}"
    assert json.loads(pedidos[-1].content) == {"nome": "Ana", "telefone": "5551977776666"}
    antes = len(pedidos)
    assert "Confira" in web.post(f"/clientes/{ID}/editar", data={"nome": "Ana", "telefone": "12"}).headers["location"]
    assert len(pedidos) == antes


def test_ficha_fica_dentro_do_painel(web):
    assert web.get(f"/clientes/{ID}").headers["location"] == "/entrar"
    web.cookies.set("acesso", "ok")
    assert 'href="/cartao/' not in web.get("/clientes").text
    html = web.get(f"/clientes/{ID}").text
    assert "Voltar para clientes" in html and "22/12/2026, 01:58" in html and "Tela de In" not in html
    r = web.post(f"/clientes/{ID}/desconto", data={"ficha": "1"})
    assert r.headers["location"].startswith(f"/clientes/{ID}?aviso=")
    assert web.post(f"/clientes/{ID}/desconto").headers["location"].startswith("/clientes?aviso=")


def test_cartao_da_cliente_nao_leva_ao_painel(web):
    html = web.get("/cartao/abc").text
    assert "/entrar" not in html and "/clientes" not in html


def test_pagina_inicial_e_cadastro(web, pedidos):
    assert "Cadastrar minha empresa" in web.get("/").text and pedidos == []
    assert web.post("/cadastrar", data={"convite": "oi"}).status_code == 400
    codigo = "a" * 32
    r = web.post("/cadastrar", data={"convite": f"https://teste/convite/{codigo}"})
    assert r.headers["location"] == f"/convite/{codigo}"


def test_conta_sem_empresa_vai_para_o_cadastro(web):
    web.cookies.set("acesso", "nova")
    assert web.get("/").headers["location"] == "/empresa"
    assert "Cadastre sua empresa" in web.get("/empresa").text


def test_salvar_empresa(web, pedidos):
    web.cookies.set("acesso", "ok")
    dados = {"nome": "Agatha", "contato": "51 91111-2222", "cor": "#AA3366", "total": "10", "premio": "Esmaltação"}
    r = web.post("/empresa", data={**dados, "logo": "data:image/png;base64," + PNG})
    assert "salvos" in r.headers["location"]
    enviado = json.loads(pedidos[-1].content)
    assert enviado["logo"] == PNG and enviado["cor"] == "#aa3366" and enviado["contato"] == "5551911112222"
    web.post("/empresa", data=dados)
    assert "logo" not in json.loads(pedidos[-1].content)
    antes = len(pedidos)
    svg = base64.b64encode(b"<svg onload=alert(1)>").decode()
    for ruim in ({"logo": svg}, {"cor": "red;}"}, {"total": "99"}, {"nome": " "}):
        assert web.post("/empresa", data={**dados, **ruim}).headers["location"].startswith("/empresa?aviso=")
    assert len(pedidos) == antes


def test_cartao_com_a_marca(web):
    html = web.get("/cartao/abc").text
    assert "Café &lt;Bom&gt;" in html and "Café grátis" in html and "Rua A, 1" in html and "--cor:#ffe08a" in html
    r = web.get("/icone/abc")
    assert r.headers["content-type"] == "image/png" and r.headers["x-content-type-options"] == "nosniff"


def test_contraste_das_cores():
    assert marca.texto_sobre("#ffe08a") == "#16131c" and marca.texto_sobre("#8c2f4f") == "#ffffff"
    for cor in ("#ffffff", "#ffe08a", "#00ff00", "#8c2f4f", "#000000"):
        assert marca._contraste_branco(marca._rgb(marca.escurecer(cor))) >= 5.2


def test_guardar_cartao_sem_login(web):
    assert "else guardar()" in web.get("/cartao/abc").text
    r = web.post("/cartao/abc/guardar")
    assert "carteira=w1" in r.headers["set-cookie"] and "HttpOnly" in r.headers["set-cookie"]
    assert web.post("/cartao/xyz/guardar").status_code == 404
    assert web.get("/carteira").headers["location"] == "/carteira/w1"


def test_profissional_nao_guarda_sem_querer(web):
    web.cookies.set("acesso", "ok")
    assert 'id="guardar"' in web.get("/cartao/abc").text


def test_carteira_mostra_premio_primeiro_e_marcas(web):
    html = web.get("/carteira/w1").text
    assert html.index("Prêmio liberado") < html.index("3 de 8 carimbos")
    assert "background:#ffe08a;color:#16131c" in html and "Usar neste celular" in html
    assert "Meus cartões</a>" in web.get("/carteira/w1/abc").text
    assert "Nenhum cartão" in web.get("/carteira/errada").text


def test_carteira_so_troca_com_pedido_do_proprio_site(web, pedidos):
    assert "set-cookie" not in web.get("/carteira/w1").headers
    antes = len(pedidos)
    fora = {"sec-fetch-site": "cross-site"}
    for rota in ("/carteira/w1/usar", "/carteira/w1/tirar", "/cartao/abc/guardar"):
        assert web.post(rota, headers=fora).status_code == 403
    assert len(pedidos) == antes
    assert "carteira=w1" in web.post("/carteira/w1/usar").headers["set-cookie"]
    assert web.post("/carteira/errada/usar").status_code == 404
    assert web.post("/carteira/w1/tirar", data={"codigo": "abc"}).status_code == 303
    assert web.get("/icone-carteira.png").headers["content-type"] == "image/png"


def test_menu_so_aparece_logada(web):
    for rota in ("/", "/entrar", "/cadastrar", "/cartao/abc", "/carteira/w1"):
        assert 'class="menu"' not in web.get(rota).text
    for rota in ("/agenda", "/clientes", "/procedimentos"):
        assert web.get(rota).headers["location"] == "/entrar"
    web.cookies.set("acesso", "ok")
    for rota in ("/", "/agenda", "/clientes", "/procedimentos", f"/clientes/{ID}"):
        assert 'class="menu"' in web.get(rota).text
    assert web.get("/fonte.woff2").headers["content-type"] == "font/woff2"


def test_procedimentos(web, pedidos):
    web.cookies.set("acesso", "ok")
    html = web.get("/procedimentos").text
    assert "R$ 45,50" in html and "não dá carimbo" in html
    web.post("/procedimentos", data={"nome": "Gel", "minutos": "90", "preco": "R$ 1.200,50", "carimbo": "1"})
    corpo = json.loads(pedidos[-1].content)
    assert corpo.pop("id") and corpo == {"nome": "Gel", "minutos": 90, "da_carimbo": True, "preco_centavos": 120050}
    web.post(f"/procedimentos/{ID}/editar", data={"nome": "Gel", "minutos": "90"})
    assert json.loads(pedidos[-1].content)["preco_centavos"] is None and pedidos[-1].method == "PATCH"
    antes = len(pedidos)
    for ruim in ({"preco": "abc"}, {"minutos": "2"}, {"nome": ""}):
        assert "aviso=" in web.post("/procedimentos", data={"nome": "Gel", "minutos": "90", **ruim}).headers["location"]
    assert len(pedidos) == antes


def test_toque_duplo_usa_a_mesma_chave(web, pedidos):
    web.cookies.set("acesso", "ok")
    html = web.get("/clientes").text
    chaves = re.findall(r'name="chave" value="([0-9a-f-]{36})"', html)
    assert chaves and len(set(chaves)) == len(chaves)
    for _ in range(2):
        web.post("/clientes", data={"nome": "Bia", "chave": chaves[0]})
    assert [json.loads(p.content)["id"] for p in pedidos[-2:]] == [chaves[0]] * 2
    web.post(f"/clientes/{ID}/carimbar", data={"chave": chaves[0]})
    assert json.loads(pedidos[-1].content)["p_chave"] == chaves[0]


def test_mensagens(web, pedidos):
    assert web.get("/mensagens").headers["location"] == "/entrar"
    e = {"nome": "Loja", "msg_cartao": "Olha, {cliente}! {xis}", "msg_lembrete": ""}
    assert mensagens.preencher(e, "msg_cartao", cliente="{link}", link="L") == "Olha, {link}! {xis} L"
    assert "dia 02/01 às 14:00. Loja" in mensagens.preencher(e, "msg_lembrete", cliente="A", data="02/01", hora="14:00")
    web.cookies.set("acesso", "ok")
    assert "Lembrete de horário" in web.get("/mensagens").text
    r = web.post("/mensagens", data={"msg_cartao": mensagens.PADRAO["msg_cartao"], "msg_lembrete": " Oi\r\n{hora} "})
    assert "salvas" in r.headers["location"] and pedidos[-1].method == "PATCH"
    assert json.loads(pedidos[-1].content) == {"msg_cartao": "", "msg_lembrete": "Oi\n{hora}"}
