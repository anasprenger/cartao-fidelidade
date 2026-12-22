"""Cartão fidelidade com agenda: rotas do painel e do cartão da cliente."""
import base64
import re
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

import banco
import marca
from banco import Banco, SessaoExpirada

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
    resposta.headers.setdefault("Cache-Control", "no-store")
    resposta.headers["X-Content-Type-Options"] = "nosniff"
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


class SemEmpresa(Exception):
    """A conta existe, mas a empresa ainda não foi cadastrada."""


@app.exception_handler(SemEmpresa)
def pedir_empresa(request, erro):
    return RedirectResponse("/empresa", 303)


def buscar_empresa(b: Banco) -> dict | None:
    achados = b.listar("empresas", select="nome,contato,endereco,cor,logo,total,premio")
    return achados[0] if achados else None


def minha_marca(b: Banco) -> dict:
    empresa = buscar_empresa(b)
    if not empresa:
        raise SemEmpresa
    return marca.montar(empresa)


def limpar_telefone(telefone: str) -> str | None:
    """Só números, com 55 na frente. None se estiver errado; vazio é permitido."""
    numero = re.sub(r"[^0-9]", "", telefone)
    if len(numero) in (10, 11):
        numero = "55" + numero
    return numero if len(numero) in (0, 12, 13) else None


def voltar(aviso="", pagina="/"):
    return RedirectResponse(f"{pagina}?aviso={quote(aviso)}" if aviso else pagina, 303)


def mensagem_cartao(request: Request, c: dict, empresa: str) -> str:
    return whatsapp(c["telefone"], f"Oi, {c['nome']}! Aqui está o seu cartão fidelidade ({empresa}): "
                    f"https://{request.url.netloc}/cartao/{c['codigo']}")


def whatsapp(telefone, texto):
    return f"https://wa.me/{telefone}?text={quote(texto)}"


def tela_login(request, criar=False, aviso="", status=200):
    return telas.TemplateResponse(request, "entrar.html", {
        "m": marca.montar(None), "criar": criar, "aviso": aviso}, status_code=status)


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


@app.get("/cadastrar")
def ver_cadastrar(request: Request):
    return telas.TemplateResponse(request, "cadastrar.html", {"m": marca.montar(None)})


@app.post("/cadastrar")
def cadastrar(request: Request, convite: str = Form("")):
    achado = re.search(r"([0-9a-f]{32})/?$", convite.strip().lower())
    if not achado:
        return telas.TemplateResponse(request, "cadastrar.html", {
            "m": marca.montar(None), "aviso": "Esse convite não parece completo. Confira e tente de novo."},
            status_code=400)
    return RedirectResponse(f"/convite/{achado[1]}", 303)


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


@app.get("/empresa")
def ver_empresa(request: Request, aviso: str = "", b: Banco = Depends(logada)):
    empresa = buscar_empresa(b)
    return telas.TemplateResponse(request, "empresa.html", {
        "m": marca.montar(empresa), "nova": not empresa, "aviso": aviso[:120]})


@app.post("/empresa")
def salvar_empresa(nome: str = Form(""), contato: str = Form(""), endereco: str = Form(""),
                   cor: str = Form(""), premio: str = Form(""), total: int = Form(8),
                   logo: str = Form(""), remover: bool = Form(False), b: Banco = Depends(logada)):
    nome, numero, cor = nome.strip()[:40], limpar_telefone(contato), cor.lower()
    if not nome:
        return voltar("Escreva o nome da empresa.", "/empresa")
    if numero is None:
        return voltar("Confira o contato: use DDD e número.", "/empresa")
    if not re.fullmatch(r"#[0-9a-f]{6}", cor) or not 4 <= total <= 12:
        return voltar("Confira a cor e a quantidade de carimbos.", "/empresa")
    dados = {"nome": nome, "contato": numero, "endereco": endereco.strip()[:120], "cor": cor,
             "premio": premio.strip()[:60] or "Desconto", "total": total}
    if remover:
        dados["logo"] = ""
    elif logo:
        dados["logo"] = marca.conferir_logo(logo)
        if dados["logo"] is None:
            return voltar("Não consegui usar essa imagem. Tente outra.", "/empresa")
    b.salvar_empresa(dados)
    return voltar("Dados da empresa salvos.")


@app.get("/")
def inicio(request: Request, aviso: str = ""):
    if not (request.cookies.get("acesso") or request.cookies.get("renovar")):
        return telas.TemplateResponse(request, "inicio.html", {
            "m": marca.montar(None), "tem_carteira": bool(request.cookies.get("carteira"))})
    return painel(request, aviso, logada(request))


def painel(request: Request, aviso: str, b: Banco):
    m = minha_marca(b)
    hoje, limite = agora(), agora() + timedelta(hours=24)
    clientes = b.listar("clientes", select="id,nome,telefone,codigo,carimbos", order="nome")
    agenda = b.listar("agendamentos", select="id,horario,atendido,clientes(nome,telefone)",
                      horario=f"gte.{hoje:%Y-%m-%d}", order="horario")
    for c in clientes:
        c["enviar"] = mensagem_cartao(request, c, m["nome"])
    for a in agenda:
        quando = datetime.fromisoformat(a["horario"])
        pessoa = a["clientes"]
        a["nome"], a["quando"] = pessoa["nome"], f"{quando:%d/%m, %H:%M}"
        a["perto"] = hoje <= quando <= limite
        a["lembrar"] = whatsapp(pessoa["telefone"], f"Oi, {pessoa['nome']}! Passando para lembrar do seu "
                                f"horário dia {quando:%d/%m} às {quando:%H:%M}. {m['nome']}")
    return telas.TemplateResponse(request, "painel.html", {
        "m": m, "aviso": aviso[:120], "agenda": agenda, "clientes": clientes})


def conferir_cliente(nome: str, telefone: str) -> tuple[dict, str]:
    """Limpa os dados digitados. Devolve (dados, erro)."""
    nome, numero = nome.strip()[:60], limpar_telefone(telefone)
    if not nome:
        return {}, "Escreva o nome da cliente."
    if numero is None:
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
    c, m = achados[0], minha_marca(b)
    historico = b.listar("movimentos", select="tipo,quando", cliente_id=f"eq.{cliente_id}",
                         order="id.desc", limit="20")
    for h in historico:
        quando = datetime.fromisoformat(h["quando"]).astimezone(ZoneInfo("America/Sao_Paulo"))
        h["quando"] = f"{quando:%d/%m/%Y, %H:%M}"
    return telas.TemplateResponse(request, "ficha.html", {
        **c, "m": m, "aviso": aviso[:120], "historico": historico,
        "enviar": mensagem_cartao(request, c, m["nome"])})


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
    return voltar("Carimbo adicionado." if ok else "Cartela completa: use o prêmio primeiro.",
                  f"/clientes/{cliente_id}" if ficha else "/")


@app.post("/clientes/{cliente_id}/desconto")
def usar_desconto(cliente_id: UUID, ficha: bool = Form(False), b: Banco = Depends(logada)):
    ok = b.funcao("usar_desconto", p_cliente=str(cliente_id))
    return voltar("Prêmio usado. Cartela nova iniciada." if ok else "A cartela ainda não está completa.",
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
                   "cheia": "Cartela completa: use o prêmio primeiro."}
                  .get(b.funcao("atender", p_item=str(item_id)), "Esse atendimento já estava marcado."))


@app.post("/agenda/{item_id}/cancelar")
def cancelar(item_id: UUID, b: Banco = Depends(logada)):
    b.apagar("agendamentos", id=f"eq.{item_id}", atendido="is.false")
    return voltar("Horário cancelado.")


def buscar_cartao(codigo: str) -> dict:
    achados = Banco().funcao("cartao_publico", p_codigo=codigo)
    if not achados:
        raise HTTPException(404, "Cartão não encontrado.")
    return achados[0]


@app.get("/cartao/{codigo}")
def cartao(request: Request, codigo: str):
    c = buscar_cartao(codigo)
    m = marca.montar(c["empresa"])
    if m["logo"]:
        m["logo_url"] = f"/icone/{quote(codigo, safe='')}?v={m['versao']}"
    return telas.TemplateResponse(request, "cartao.html", {"m": m, "nome": c["nome"], "carimbos": c["carimbos"],
        "codigo": codigo, "voltar": "", "tem_carteira": bool(request.cookies.get("carteira")),
        # A profissional abre links de clientes: para ela, guardar é só pelo botão.
        "automatico": not (request.cookies.get("acesso") or request.cookies.get("renovar"))})


@app.get("/icone/{codigo}")
def icone(codigo: str):
    """Logo da empresa, usado no cartão e no ícone da Tela de Início."""
    dados = base64.b64decode((buscar_cartao(codigo)["empresa"] or {}).get("logo", ""))
    if not dados:
        raise HTTPException(404, "Sem logo.")
    return Response(dados, media_type=marca.tipo_imagem(dados),
                    headers={"Cache-Control": "private, max-age=86400"})


# Carteira da cliente: sem login. O código secreto fica em um cookie do navegador e no
# endereço da carteira, que é o que o ícone da Tela de Início abre.

def exigir_mesmo_site(request: Request):
    """Impede que outro site troque ou altere a carteira do aparelho."""
    if request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
        raise HTTPException(403, "Pedido recusado.")


def lembrar_carteira(resposta, codigo: str):
    resposta.set_cookie("carteira", codigo, max_age=400 * 24 * 3600, httponly=True, secure=True, samesite="lax")
    return resposta


@app.post("/cartao/{codigo}/guardar", dependencies=[Depends(exigir_mesmo_site)])
def guardar(request: Request, codigo: str):
    carteira = Banco().funcao("guardar_cartao", p_cartao=codigo, p_carteira=request.cookies.get("carteira", ""))
    if not carteira:
        raise HTTPException(404, "Cartão não encontrado.")
    return lembrar_carteira(JSONResponse({"ok": True}), carteira)


@app.get("/carteira")
def minha_carteira(request: Request):
    codigo = request.cookies.get("carteira")
    return RedirectResponse(f"/carteira/{quote(codigo, safe='')}" if codigo else "/", 303)


@app.get("/carteira/{carteira}")
def ver_carteira(request: Request, carteira: str):
    cartoes = Banco().funcao("ver_carteira", p_carteira=carteira)
    for c in cartoes:
        c["m"] = marca.montar(c["empresa"])
        c["falta"] = max(c["m"]["total"] - c["carimbos"], 0)
    cartoes.sort(key=lambda c: c["falta"] > 0)  # prêmios liberados primeiro
    endereco = f"https://{request.url.netloc}/carteira/{quote(carteira, safe='')}"
    return telas.TemplateResponse(request, "carteira.html", {
        "m": marca.montar(None), "cartoes": cartoes, "carteira": carteira,
        "deste_aparelho": request.cookies.get("carteira") == carteira,
        "copia": "https://wa.me/?text=" + quote(f"Minha carteira de cartões fidelidade: {endereco}")})


@app.get("/carteira/{carteira}/{codigo}")
def cartao_da_carteira(request: Request, carteira: str, codigo: str):
    c = buscar_cartao(codigo)
    m = marca.montar(c["empresa"])
    if m["logo"]:
        m["logo_url"] = f"/icone/{quote(codigo, safe='')}?v={m['versao']}"
    return telas.TemplateResponse(request, "cartao.html", {
        "m": m, "nome": c["nome"], "carimbos": c["carimbos"], "codigo": codigo,
        "voltar": f"/carteira/{quote(carteira, safe='')}"})


@app.post("/carteira/{carteira}/usar", dependencies=[Depends(exigir_mesmo_site)])
def usar_carteira(request: Request, carteira: str):
    ok = Banco().funcao("juntar_carteiras", p_de=request.cookies.get("carteira", ""), p_para=carteira)
    if not ok:
        raise HTTPException(404, "Carteira não encontrada.")
    return lembrar_carteira(RedirectResponse(f"/carteira/{quote(carteira, safe='')}", 303), carteira)


@app.post("/carteira/{carteira}/tirar", dependencies=[Depends(exigir_mesmo_site)])
def tirar(carteira: str, codigo: str = Form("")):
    Banco().funcao("tirar_cartao", p_carteira=carteira, p_cartao=codigo)
    return RedirectResponse(f"/carteira/{quote(carteira, safe='')}", 303)


@app.get("/icone-carteira.png")
def icone_carteira():
    return FileResponse(Path(__file__).parent / "templates" / "carteira.png",
                        headers={"Cache-Control": "public, max-age=86400"})
