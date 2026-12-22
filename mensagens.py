"""Textos do WhatsApp. A empresa pode trocar o texto e usar os campos entre chaves."""
import re

PADRAO = {
    "msg_cartao": "Oi, {cliente}! Aqui está o seu cartão fidelidade ({empresa}): {link}",
    "msg_lembrete": "Oi, {cliente}! Passando para lembrar do seu horário dia {data} às {hora}. {empresa}",
}
CAMPOS = {
    "msg_cartao": ["cliente", "empresa", "link", "premio"],
    "msg_lembrete": ["cliente", "empresa", "data", "hora", "procedimento"],
}


def texto(empresa: dict, qual: str) -> str:
    return empresa.get(qual) or PADRAO[qual]


def preencher(empresa: dict, qual: str, **valores) -> str:
    """Troca os campos de uma vez só. Campo desconhecido fica como foi escrito."""
    modelo = texto(empresa, qual)
    if qual == "msg_cartao" and "{link}" not in modelo:
        modelo += " {link}"  # sem o link a cliente não recebe o cartão
    valores["empresa"] = empresa["nome"]
    return re.sub(r"\{(\w+)\}", lambda c: str(valores.get(c[1], c[0])), modelo).strip()
