"""Cartão fidelidade com agenda: rotas do painel e do cartão da cliente."""
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

import banco
from banco import Banco, SessaoExpirada

TOTAL = 8
STUDIO = os.getenv("NOME_STUDIO", "Agatha Unhas")

app = FastAPI(title="Cartão fidelidade", docs_url=None, redoc_url=None, openapi_url=None)
telas = Jinja2Templates(directory=Path(__file__).parent / "templates")


def agora() -> datetime:
    """Hora de Brasília, igual à que a profissional digita na agenda."""
    return datetime.now(ZoneInfo("America/Sao_Paulo")).replace(tzinfo=None, microsecond=0)


def guardar_login(resposta, login: dict):
    seguro = {"httponly": True, "secure": True, "samesite": "lax"}
    resposta.set_cookie("acesso", login["access_token"], max_age=login["expires_in"] - 60, **seguro)
    resposta.set_cookie("renovar", login["refresh_token"], max_age=30 * 24 * 3600, **seguro)


@app.middleware("http")
async def cookies_e_cabecalhos(request: Request, seguir):
    resposta = await seguir(request)
    if login := getattr(request.state, "login", None):
        guardar_login(resposta, login)
    resposta.headers["Cache-Control"] = "no-store"
    resposta.headers["Referrer-Policy"] = "no-referrer"
    resposta.headers["X-Frame-Options"] = "DENY"
    return resposta


@app.exception_handler(SessaoExpirada)
def sem_sessao(request, erro):
    r = RedirectResponse("/entrar", 303)
    r.delete_cookie("acesso")
    r.delete_cookie("renovar")
    return r


@app.exception_handler(httpx.HTTPError)
def banco_fora(request, erro):
    return HTMLResponse("<meta name=viewport content='width=device-width'><p>O banco não respondeu. "
                        "Tente de novo em instantes.</p>", 503)


def logada(request: Request) -> Banco:
    """Exige login. Se o acesso de 1 hora venceu, renova sem pedir a senha."""
    token = request.cookies.get("acesso")
    if not token and (velho := request.cookies.get("renovar")):
        if login := banco.renovar(velho):
            request.state.login = login
            token = login["access_token"]
    if not token:
        raise SessaoExpirada
    return Banco(token)


def voltar(aviso="", pagina="/"):
    return RedirectResponse(f"{pagina}?aviso={quote(aviso)}" if aviso else pagina, 303)


def mensagem_cartao(request: Request, c: dict) -> str:
    return whatsapp(c["telefone"], f"Oi, {c['nome']}! Aqui está o seu cartão fidelidade: "
                    f"https://{request.url.netloc}/cartao/{c['codigo']}")


def whatsapp(telefone, texto):
    return f"https://wa.me/{telefone}?text={quote(texto)}"


def tela_login(request, criar=False, aviso="", status=200):
    return telas.TemplateResponse(request, "entrar.html", {
        "studio": STUDIO, "criar": criar, "aviso": aviso}, status_code=status)


@app.get("/entrar")
def ver_entrar(request: Request):
    return tela_login(request)


@app.post("/entrar")
def entrar(request: Request, email: str = Form(""), senha: str = Form("")):
    r = banco.autenticar("token?grant_type=password", {"email": email.strip(), "password": senha})
    if r.status_code != 200:
        return tela_login(request, aviso="E-mail ou senha incorretos.", status=401)
    request.state.login = r.json()
    return voltar()


@app.get("/convite/{codigo}")
def ver_convite(request: Request, codigo: str):
    return tela_login(request, criar=True)


@app.post("/convite/{codigo}")
def aceitar_convite(request: Request, codigo: str, email: str = Form(""), senha: str = Form("")):
    """Cria o acesso com um convite de uso único e já entra no painel."""
    resultado = Banco().funcao("aceitar_convite", p_codigo=codigo, p_email=email, p_senha=senha)
    if resultado != "ok":
        return tela_login(request, True, {
            "dados": "Confira o e-mail e use uma senha de 8 a 72 caracteres.",
            "email": "Esse e-mail já tem acesso. Use outro ou entre com ele.",
        }.get(resultado, "Este convite já foi usado ou venceu."), 400)
    return entrar(request, email, senha)


@app.post("/sair")
def sair():
    r = RedirectResponse("/entrar", 303)
    r.delete_cookie("acesso")
    r.delete_cookie("renovar")
    return r


@app.get("/")
def painel(request: Request, aviso: str = "", b: Banco = Depends(logada)):
    hoje, limite = agora(), agora() + timedelta(hours=24)
    clientes = b.listar("clientes", select="id,nome,telefone,codigo,carimbos", order="nome")
    agenda = b.listar("agendamentos", select="id,horario,atendido,clientes(nome,telefone)",
                      horario=f"gte.{hoje:%Y-%m-%d}", order="horario")
    for c in clientes:
        c["enviar"] = mensagem_cartao(request, c)
    for a in agenda:
        quando = datetime.fromisoformat(a["horario"])
        pessoa = a["clientes"]
        a["nome"], a["quando"] = pessoa["nome"], f"{quando:%d/%m, %H:%M}"
        a["perto"] = hoje <= quando <= limite
        a["lembrar"] = whatsapp(pessoa["telefone"], f"Oi, {pessoa['nome']}! Passando para lembrar do seu "
                                f"horário dia {quando:%d/%m} às {quando:%H:%M}.")
    return telas.TemplateResponse(request, "painel.html", {
        "studio": STUDIO, "aviso": aviso[:120], "agenda": agenda, "clientes": clientes, "total": TOTAL})


def conferir_cliente(nome: str, telefone: str) -> tuple[dict, str]:
    """Limpa os dados digitados. Devolve (dados, erro)."""
    nome, numero = nome.strip()[:60], re.sub(r"[^0-9]", "", telefone)
    if not nome:
        return {}, "Escreva o nome da cliente."
    if len(numero) in (10, 11):
        numero = "55" + numero
    if numero and len(numero) not in (12, 13):
        return {}, "Confira o WhatsApp: use DDD e número."
    return {"nome": nome, "telefone": numero}, ""


@app.post("/clientes")
def nova_cliente(nome: str = Form(""), telefone: str = Form(""), b: Banco = Depends(logada)):
    dados, erro = conferir_cliente(nome, telefone)
    if erro:
        return voltar(erro)
    b.inserir("clientes", dados)
    return voltar(f"Cadastro feito: {dados['nome']}.")


@app.get("/clientes/{cliente_id}")
def ficha(request: Request, cliente_id: UUID, aviso: str = "", b: Banco = Depends(logada)):
    """Visão da profissional: o cartão dentro do painel, com ações e histórico."""
    achados = b.listar("clientes", select="id,nome,telefone,codigo,carimbos", id=f"eq.{cliente_id}")
    if not achados:
        return voltar("Cliente não encontrada.")
    c = achados[0]
    historico = b.listar("movimentos", select="tipo,quando", cliente_id=f"eq.{cliente_id}",
                         order="id.desc", limit="20")
    for m in historico:
        quando = datetime.fromisoformat(m["quando"]).astimezone(ZoneInfo("America/Sao_Paulo"))
        m["quando"] = f"{quando:%d/%m/%Y, %H:%M}"
    return telas.TemplateResponse(request, "ficha.html", {
        "studio": STUDIO, "total": TOTAL, "aviso": aviso[:120], "historico": historico,
        "enviar": mensagem_cartao(request, c), **c})


@app.post("/clientes/{cliente_id}/editar")
def editar_cliente(cliente_id: UUID, nome: str = Form(""), telefone: str = Form(""),
                   b: Banco = Depends(logada)):
    dados, erro = conferir_cliente(nome, telefone)
    if erro:
        return voltar(erro)
    b.atualizar("clientes", dados, id=f"eq.{cliente_id}")
    return voltar(f"Dados atualizados: {dados['nome']}.")


@app.post("/clientes/{cliente_id}/carimbar")
def carimbar(cliente_id: UUID, ficha: bool = Form(False), b: Banco = Depends(logada)):
    ok = b.funcao("carimbar", p_cliente=str(cliente_id))
    return voltar("Carimbo adicionado." if ok else "Cartela completa: use o desconto primeiro.",
                  f"/clientes/{cliente_id}" if ficha else "/")


@app.post("/clientes/{cliente_id}/desconto")
def usar_desconto(cliente_id: UUID, ficha: bool = Form(False), b: Banco = Depends(logada)):
    ok = b.funcao("usar_desconto", p_cliente=str(cliente_id))
    return voltar("Desconto usado. Cartela nova iniciada." if ok else "A cartela ainda não está completa.",
                  f"/clientes/{cliente_id}" if ficha else "/")


@app.post("/clientes/{cliente_id}/excluir")
def excluir_cliente(cliente_id: UUID, b: Banco = Depends(logada)):
    b.apagar("clientes", id=f"eq.{cliente_id}")
    return voltar("Cliente excluída.")


@app.post("/agenda")
def agendar(cliente_id: UUID = Form(), horario: str = Form(""), b: Banco = Depends(logada)):
    try:
        quando = datetime.strptime(horario, "%Y-%m-%dT%H:%M")
    except ValueError:
        return voltar("Escolha o dia e o horário.")
    if quando < agora():
        return voltar("Esse horário já passou.")
    ok = b.inserir("agendamentos", {"cliente_id": str(cliente_id), "horario": quando.isoformat()})
    return voltar("Horário marcado." if ok else "Já existe cliente nesse horário.")


@app.post("/agenda/{item_id}/atendida")
def atendida(item_id: UUID, b: Banco = Depends(logada)):
    return voltar({"ok": "Atendimento marcado e carimbo adicionado.",
                   "cheia": "Cartela completa: use o desconto primeiro."}
                  .get(b.funcao("atender", p_item=str(item_id)), "Esse atendimento já estava marcado."))


@app.post("/agenda/{item_id}/cancelar")
def cancelar(item_id: UUID, b: Banco = Depends(logada)):
    b.apagar("agendamentos", id=f"eq.{item_id}", atendido="is.false")
    return voltar("Horário cancelado.")


@app.get("/cartao/{codigo}")
def cartao(request: Request, codigo: str):
    achados = Banco().funcao("cartao_publico", p_codigo=codigo)
    if not achados:
        raise HTTPException(404, "Cartão não encontrado.")
    return telas.TemplateResponse(request, "cartao.html", {"studio": STUDIO, "total": TOTAL, **achados[0]})
