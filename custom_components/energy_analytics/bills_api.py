"""API das contas da EDP: upload (view), leitura (servico/WS) e confirmacao.

A parte pura e de arquivo (`decidir_destino`, `processar_upload`, `confirmar`, `texto_notificacao`)
nao importa o homeassistant no nivel do modulo, para rodar nos testes sob `uv run`. Tudo que toca
o HA (view, notificacao, executor) importa dentro da funcao. As funcoes SINCRONAS fazem I/O de
arquivo: chamar sempre pelo executor GERAL (`hass.async_add_executor_job`), nunca no event loop.
"""
from __future__ import annotations

import functools
import json
import logging
import os
import re
import uuid
from typing import TYPE_CHECKING

try:  # dentro do HA (pacote) ou carregado solto pelos testes
    from . import const, edp_reader
except ImportError:  # pragma: no cover
    import const
    import edp_reader

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
_OVERHEAD_MULTIPART = 64 * 1024  # content_length inclui fronteiras/cabecalhos alem do arquivo
EXTENSOES = ("pdf", "xml")
_REF_RE = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
_PREFIXO_TMP = ".upload-"
_LOCK_KEY = "bills_lock"
_VIEW_DONE = "bills_view_registered"
_SERVICE_DONE = "bills_service_registered"
NOTIF_ID = "energy_analytics_contas"
SERVICE_LER_CONTAS = "ler_contas"


# ------------------------------------------------------------------ parte pura
def decidir_destino(ref: str | None, ext: str, sha_novo: str,
                    sha_existente: str | None,
                    outro_formato: bool | None = None) -> tuple[str, str]:
    """(acao, mensagem): "gravar" | "ignorar" | "recusar". Pura, sem I/O.

    `sha_existente` e' o hash do arquivo ja' guardado com a MESMA referencia e extensao (None se
    nao ha). `outro_formato`: ja' existe o OUTRO formato (pdf/xml) do mesmo mes; so' muda o aviso
    (ler_conta prefere o XML). Conteudo diferente para um mes que ja existe e' RECUSADO: nunca se sobrescreve conta.
    """
    if ext not in EXTENSOES:
        return "recusar", "Só são aceitos arquivos .pdf ou .xml."
    if not ref or not _REF_RE.fullmatch(ref):
        return "recusar", "Conta não reconhecida: referência não encontrada no arquivo."
    if sha_existente is None:
        msg = f"Conta {ref} ({ext}) gravada."
        if outro_formato and ext == "xml":
            msg += f" Atenção: o XML passa a prevalecer sobre o PDF de {ref}."
        elif outro_formato and ext == "pdf":
            msg += " Enviado PDF; o XML existente continua prevalecendo."
        return "gravar", msg
    if sha_existente == sha_novo:
        return "ignorar", f"Conta {ref} ({ext}) já estava gravada com o mesmo conteúdo."
    return "recusar", (f"O mês {ref} já existe com conteúdo diferente; nada foi sobrescrito. "
                       "Apague o arquivo antigo na pasta se quiser substituí-lo.")


def _ler_referencia(caminho: str, ext: str) -> str | None:
    """Referencia (AAAA-MM) lida do CONTEUDO. Arquivo ruim -> None (nunca levanta)."""
    try:
        c = edp_reader.ler_xml(caminho) if ext == "xml" else edp_reader.ler_pdf(caminho)
    except Exception:  # noqa: BLE001 - arquivo do usuario; so' a classe do erro vai ao log
        return None
    ref = c.get("referencia") if isinstance(c, dict) else None
    return ref if isinstance(ref, str) and _REF_RE.fullmatch(ref) else None


def _remover(caminho: str) -> None:
    try:
        os.remove(caminho)
    except OSError:
        pass


def _criar_sem_sobrescrever(origem: str, destino: str) -> None:
    """Cria `destino` so' se nao existir (FileExistsError caso contrario). Hard link; se o
    sistema de arquivos nao suporta (ex.: SMB/exFAT em /media), copia com open(..., "xb")."""
    try:
        os.link(origem, destino)
        return
    except FileExistsError:
        raise
    except OSError:
        pass
    with open(origem, "rb") as src:
        dst = open(destino, "xb")  # FileExistsError aqui: o arquivo e' de outro, nao se mexe nele
        try:
            with dst:
                for bloco in iter(lambda: src.read(1 << 16), b""):
                    dst.write(bloco)
        except BaseException:
            _remover(destino)  # copia parcial: nao deixar um AAAA-MM.xml truncado na pasta
            raise


def descrever_erro_pasta(err: BaseException) -> str:
    """Texto pt-BR para o usuario; nunca a mensagem do erro (pode ter caminho/dados), so' a classe
    quando nao ha' um caso conhecido."""
    if isinstance(err, FileNotFoundError):
        return f"a pasta {const.BILLS_DIR} não existe"
    if isinstance(err, PermissionError):
        return f"sem permissão para acessar a pasta {const.BILLS_DIR}"
    return f"falha ao ler as contas ({type(err).__name__})"


def processar_upload(pasta: str, tmp: str, ext: str) -> dict:
    """Decide o destino do arquivo temporario `tmp` e o move ou apaga. BLOQUEANTE (executor).

    O nome final e' SEMPRE `AAAA-MM.<ext>` derivado do conteudo; o nome enviado pelo cliente
    nunca chega aqui. -> {acao, referencia, mensagem}.
    """
    ext = (ext or "").lower()
    try:
        ref = _ler_referencia(tmp, ext) if ext in EXTENSOES else None
        destino = os.path.join(pasta, f"{ref}.{ext}") if ref else None
        sha_novo = edp_reader._sha(tmp)
        outro = "pdf" if ext == "xml" else "xml"
        tem_outro = bool(ref) and os.path.exists(os.path.join(pasta, f"{ref}.{outro}"))
        sha_exist = edp_reader._sha(destino) if destino and os.path.exists(destino) else None
        acao, msg = decidir_destino(ref, ext, sha_novo, sha_exist, tem_outro)
        if acao == "gravar":
            # os.link nao sobrescreve: se um processo externo criou o destino depois da decisao,
            # levanta FileExistsError e a decisao e' refeita com o conteudo que de fato esta la'.
            try:
                _criar_sem_sobrescrever(tmp, destino)
            except FileExistsError:
                sha_exist = edp_reader._sha(destino)
                acao, msg = decidir_destino(ref, ext, sha_novo, sha_exist, tem_outro)
    finally:
        if tmp:
            _remover(tmp)
    return {"acao": acao, "referencia": ref, "mensagem": msg}


def confirmar(pasta: str, referencia: str) -> bool:
    """Marca `confirmada: true` da conta no contas.json (.tmp + os.replace). BLOQUEANTE.

    False se o arquivo nao existe/esta corrompido ou a referencia nao esta nele."""
    destino = os.path.join(pasta, "contas.json")
    try:
        with open(destino, encoding="utf-8") as f:
            dados = json.load(f)
    except (OSError, ValueError):
        return False
    contas = dados.get("contas") if isinstance(dados, dict) else None
    if not isinstance(contas, list):
        return False
    achou = False
    for c in contas:
        if isinstance(c, dict) and c.get("referencia") == referencia:
            c["confirmada"] = True
            achou = True
    if not achou:
        return False
    with open(destino + ".tmp", "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)
    os.replace(destino + ".tmp", destino)
    return True


def texto_notificacao(resultado: dict) -> str:
    """Mensagem da notificacao: referencias, nomes de arquivo (AAAA-MM) e classe do erro. Nada
    pessoal: o contas.json ja' nao tem esses campos e aqui so' se le o que e' listado abaixo."""
    lidas = resultado.get("lidas_agora") or []
    falhas = resultado.get("falhas") or []
    total = len(resultado.get("contas") or [])
    linhas = [f"Contas no índice: {total}."]
    linhas.append("Lidas agora: " + (", ".join(lidas) if lidas else "nenhuma (tudo já estava em dia)") + ".")
    if falhas:
        linhas.append("Falhas: " + "; ".join(
            f"{f.get('arquivo')} ({f.get('motivo')})" for f in falhas if isinstance(f, dict)) + ".")
    return "\n".join(linhas)


# ------------------------------------------------------------------ lado HA
def _lock(hass: "HomeAssistant"):
    import asyncio
    dom = hass.data.setdefault(const.DOMAIN, {})
    lock = dom.get(_LOCK_KEY)
    if lock is None:
        lock = dom[_LOCK_KEY] = asyncio.Lock()
    return lock


def _notificar(hass: "HomeAssistant", mensagem: str) -> None:
    from homeassistant.components import persistent_notification

    persistent_notification.async_create(
        hass, mensagem, title="Energy Analytics: contas da EDP", notification_id=NOTIF_ID)


async def async_ler_contas(hass: "HomeAssistant") -> dict:
    """Varre a pasta, regrava o contas.json (executor geral) e notifica. Devolve o resultado."""
    async with _lock(hass):
        try:
            resultado = await hass.async_add_executor_job(edp_reader.gravar, const.BILLS_DIR)
        except Exception as err:  # noqa: BLE001 - qualquer falha vira aviso, sem dados pessoais
            _LOGGER.warning("Leitura das contas falhou: %s", type(err).__name__)
            _notificar(hass, f"Não foi possível ler as contas: {descrever_erro_pasta(err)}.")
            raise
    _notificar(hass, texto_notificacao(resultado))
    return resultado


async def async_confirmar(hass: "HomeAssistant", referencia: str) -> bool:
    async with _lock(hass):
        return await hass.async_add_executor_job(confirmar, const.BILLS_DIR, referencia)


def resumo_contas(contas: list) -> list:
    """Contas para o painel, sem identificadores da instalacao/nota fiscal."""
    return [{k: v for k, v in c.items() if k not in ("instalacao", "nota_fiscal")} for c in contas]


def caminho_pdf(pasta: str, referencia: str) -> str | None:
    """PDF guardado do mes, ou None. A referencia e' validada antes de virar caminho. BLOQUEANTE."""
    if not _REF_RE.fullmatch(referencia or ""):
        return None
    caminho = os.path.join(pasta, f"{referencia}.pdf")
    return caminho if os.path.isfile(caminho) else None


def marcar_pdfs(pasta: str, contas: list) -> list:
    """Acrescenta `pdf: bool` a cada conta (a lida do XML pode nao ter PDF). BLOQUEANTE."""
    return [{**c, "pdf": caminho_pdf(pasta, c.get("referencia")) is not None} for c in contas]


@functools.lru_cache(maxsize=1)
def _view_cls():
    """Define a view sob demanda: o import do HA fica fora do nivel do modulo."""
    from aiohttp import web
    from homeassistant.components.http import HomeAssistantView

    class BillsUploadView(HomeAssistantView):
        def __init__(self, hass) -> None:
            self._hass = hass

        url = "/api/energy_analytics/bills"
        name = "api:energy_analytics:bills"
        requires_auth = True

        async def post(self, request: web.Request) -> web.Response:
            user = request.get("hass_user")
            if user is None or not user.is_admin:
                return self.json({"acao": "recusar", "referencia": None,
                                  "mensagem": "Apenas administradores podem enviar contas."}, 403)
            return await _tratar_upload(self._hass, request, self)

    return BillsUploadView


def _recusa(view, mensagem: str, status: int):
    return view.json({"acao": "recusar", "referencia": None, "mensagem": mensagem}, status)


async def _tratar_upload(hass: "HomeAssistant", request, view):
    cl = request.content_length
    if cl is not None and cl > MAX_UPLOAD_BYTES + _OVERHEAD_MULTIPART:
        return _recusa(view, "Arquivo maior que 10 MB.", 413)
    try:
        reader = await request.multipart()
        campo = await reader.next()
    except Exception:  # noqa: BLE001 - corpo malformado
        return _recusa(view, "Envio inválido: use multipart com o campo \"file\".", 400)
    if campo is None or getattr(campo, "name", None) != "file":
        return _recusa(view, "Envio inválido: falta o campo \"file\".", 400)
    # So' a extensao do nome do cliente e' usada (para escolher o parser); o nome nunca vira caminho.
    ext = os.path.splitext(campo.filename or "")[1].lstrip(".").lower()
    if ext not in EXTENSOES:
        return _recusa(view, "Só são aceitos arquivos .pdf ou .xml.", 400)

    tmp = os.path.join(const.BILLS_DIR, f"{_PREFIXO_TMP}{uuid.uuid4().hex}")
    total = 0
    fh = None
    try:
        fh = await hass.async_add_executor_job(open, tmp, "wb")
        while True:
            chunk = await campo.read_chunk(64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_UPLOAD_BYTES:  # cl pode mentir ou faltar (chunked): limite no fluxo
                return _recusa(view, "Arquivo maior que 10 MB.", 413)
            await hass.async_add_executor_job(fh.write, chunk)
        await hass.async_add_executor_job(fh.close)
        fh = None
        async with _lock(hass):
            r = await hass.async_add_executor_job(processar_upload, const.BILLS_DIR, tmp, ext)
        tmp = None
    except OSError as err:
        _LOGGER.warning("Upload de conta falhou: %s", type(err).__name__)
        motivo = (f"A pasta {const.BILLS_DIR} não existe." if isinstance(err, FileNotFoundError)
                  else "Não foi possível gravar na pasta das contas.")
        return _recusa(view, motivo, 500)
    finally:
        if fh is not None:
            await hass.async_add_executor_job(fh.close)
        if tmp is not None:
            await hass.async_add_executor_job(_remover, tmp)
    return view.json(r, 200 if r["acao"] != "recusar" else 409)


@functools.lru_cache(maxsize=1)
def _pdf_view_cls():
    """Entrega o PDF de um mes. O painel abre a URL assinada (`auth/sign_path`) em outra janela."""
    from aiohttp import web
    from homeassistant.components.http import HomeAssistantView

    class BillsPdfView(HomeAssistantView):
        def __init__(self, hass) -> None:
            self._hass = hass

        url = "/api/energy_analytics/bills/{referencia}.pdf"
        name = "api:energy_analytics:bills:pdf"
        requires_auth = True

        async def get(self, request: web.Request, referencia: str) -> web.StreamResponse:
            user = request.get("hass_user")
            if user is None or not user.is_admin:  # a conta tem nome, CPF e endereco
                return web.Response(status=403, text="Apenas administradores podem ver as contas.")
            caminho = await self._hass.async_add_executor_job(caminho_pdf, const.BILLS_DIR, referencia)
            if caminho is None:
                return web.Response(status=404, text="Não há PDF para este mês.")
            return web.FileResponse(caminho, headers={
                "Content-Type": "application/pdf",
                "Content-Disposition": f'inline; filename="EDP-{referencia}.pdf"',
                "Cache-Control": "private, no-store"})

    return BillsPdfView


def async_register_view(hass: "HomeAssistant") -> None:
    dom = hass.data.setdefault(const.DOMAIN, {})
    if not dom.get(_VIEW_DONE):  # o router do aiohttp nao aceita a mesma rota duas vezes
        hass.http.register_view(_view_cls()(hass))
        hass.http.register_view(_pdf_view_cls()(hass))
        dom[_VIEW_DONE] = True


def async_register_service(hass: "HomeAssistant") -> None:
    dom = hass.data.setdefault(const.DOMAIN, {})
    if dom.get(_SERVICE_DONE):
        return

    async def _handler(call) -> None:
        await async_ler_contas(hass)

    hass.services.async_register(const.DOMAIN, SERVICE_LER_CONTAS, _handler)
    dom[_SERVICE_DONE] = True
