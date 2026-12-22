"""Conversa com o Supabase (login e banco) pela API REST."""
import os

import httpx

# A chave "publishable" é feita para ser pública: quem protege os dados é o RLS
# (veja supabase/001_tabelas.sql). Nunca coloque aqui a chave secreta (service_role).
URL = os.getenv("SUPABASE_URL", "https://cikhwjjvztgjvomgymtr.supabase.co")
CHAVE = os.getenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_DlpfS2OMiGgxOTM6BcPXEQ__X2IO2uw")

http = httpx.Client(base_url=URL, headers={"apikey": CHAVE}, timeout=10)


class SessaoExpirada(Exception):
    """O token de login não vale mais."""


def autenticar(caminho: str, dados: dict) -> httpx.Response:
    return http.post(f"/auth/v1/{caminho}", json=dados)


def renovar(refresh_token: str) -> dict | None:
    r = autenticar("token?grant_type=refresh_token", {"refresh_token": refresh_token})
    return r.json() if r.status_code == 200 else None


class Banco:
    """Consultas feitas em nome de quem está logada (ou de ninguém, no cartão público)."""

    def __init__(self, token: str | None = None):
        self.cabecalho = {"Authorization": f"Bearer {token}"} if token else {}

    def _pedir(self, metodo, caminho, **kw) -> httpx.Response:
        r = http.request(metodo, f"/rest/v1/{caminho}", headers=self.cabecalho, **kw)
        if r.status_code == 401:
            raise SessaoExpirada
        return r

    def listar(self, tabela: str, **filtros) -> list[dict]:
        r = self._pedir("GET", tabela, params=filtros)
        r.raise_for_status()
        return r.json()

    def inserir(self, tabela: str, dados: dict) -> bool:
        """Devolve False se já existir uma linha igual (erro 409 do banco)."""
        r = self._pedir("POST", tabela, json=dados)
        if r.status_code == 409:
            return False
        r.raise_for_status()
        return True

    def salvar_empresa(self, dados: dict) -> None:
        """Cria a empresa da conta ou atualiza a que já existe."""
        r = http.post("/rest/v1/empresas", params={"on_conflict": "dona_id"}, json=dados,
                      headers={**self.cabecalho, "Prefer": "resolution=merge-duplicates"})
        if r.status_code == 401:
            raise SessaoExpirada
        r.raise_for_status()

    def atualizar(self, tabela: str, dados: dict, **filtros) -> None:
        self._pedir("PATCH", tabela, params=filtros, json=dados).raise_for_status()

    def apagar(self, tabela: str, **filtros) -> None:
        self._pedir("DELETE", tabela, params=filtros).raise_for_status()

    def funcao(self, nome: str, **dados):
        r = self._pedir("POST", f"rpc/{nome}", json=dados)
        r.raise_for_status()
        return r.json() if r.content else None
