"""Marca da empresa: cores com contraste garantido e validação do logo."""
import base64
import binascii
import hashlib
import re

SISTEMA = "Cartão Fidelidade"
PADRAO = {"nome": SISTEMA, "contato": "", "endereco": "", "cor": "#c3aef5", "logo": "",
          "total": 8, "premio": "Desconto"}


def _rgb(cor):
    return [int(cor[i:i + 2], 16) for i in (1, 3, 5)]


def _luz(rgb):
    """Luminância relativa, pela fórmula das diretrizes de acessibilidade (WCAG)."""
    r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (c / 255 for c in rgb))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contraste_branco(rgb):
    return 1.05 / (_luz(rgb) + 0.05)


def texto_sobre(cor):
    """Texto branco ou escuro, o que der para ler melhor em cima da cor."""
    luz = _luz(_rgb(cor))
    return "#ffffff" if 1.05 / (luz + 0.05) >= (luz + 0.05) / (_luz(_rgb("#16131c")) + 0.05) else "#16131c"


def escurecer(cor):
    """Escurece a cor até ela ser legível como texto e botão no fundo claro."""
    rgb = _rgb(cor)
    while _contraste_branco(rgb) < 5.2:
        rgb = [int(c * 0.93) for c in rgb]
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def clarear(cor, quanto):
    """Mistura a cor com branco. quanto=0.1 deixa só 10% da cor."""
    return "#{:02x}{:02x}{:02x}".format(*(round(255 - (255 - c) * quanto) for c in _rgb(cor)))


def montar(empresa):
    """Junta os dados da empresa com o que as telas precisam."""
    m = {**PADRAO, **(empresa or {})}
    m["sobre"], m["forte"] = texto_sobre(m["cor"]), escurecer(m["cor"])
    m["fundo"], m["suave"] = clarear(m["cor"], 0.12), clarear(m["cor"], 0.32)
    m["versao"] = hashlib.sha256(m["logo"].encode()).hexdigest()[:10]
    m["logo_url"] = f"data:{tipo_imagem(base64.b64decode(m['logo']))};base64,{m['logo']}" if m["logo"] else ""
    return m


def tipo_imagem(dados: bytes) -> str:
    if dados.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return "image/jpeg" if dados.startswith(b"\xff\xd8\xff") else ""


def conferir_logo(texto: str) -> str | None:
    """Aceita só PNG ou JPEG pequeno. Devolve o base64 limpo ou None."""
    texto = re.sub(r"^data:image/(png|jpeg);base64,", "", texto)
    if len(texto) > 125_000:
        return None
    try:
        return texto if tipo_imagem(base64.b64decode(texto, validate=True)) else None
    except (binascii.Error, ValueError):
        return None
