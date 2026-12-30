"""
Mantém o servidor acordado no Render.

O plano gratuito desliga o serviço depois de 15 minutos sem receber pedido, e
o próximo a chegar espera quase um minuto. Enquanto está no ar, o servidor
chama o próprio endereço público a cada 10 minutos: o pedido passa pela
entrada do Render e conta como visita.

Só roda no Render, que preenche RENDER_EXTERNAL_URL sozinho; MANTER_ACORDADO=false
desliga. Um serviço no ar o mês inteiro gasta até 744 das 750 horas gratuitas
do workspace.
"""

from __future__ import annotations

import logging
import os
import threading

import httpx

log = logging.getLogger(__name__)

INTERVALO_SEGUNDOS = 10 * 60
# Depois de uma falha, tenta de novo logo: ainda cabe antes dos 15 minutos.
NOVA_TENTATIVA_SEGUNDOS = 60


def endereco() -> str | None:
    """O /health público deste serviço, ou None quando não há o que cutucar."""
    if os.getenv("MANTER_ACORDADO", "true").strip().lower() in {"false", "0", "nao", "não"}:
        return None
    url = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    return f"{url}/health" if url.startswith("https://") else None


def cutucar(url: str) -> bool:
    try:
        return httpx.get(url, timeout=30, headers={"User-Agent": "AssessorIA-cutucao"}).is_success
    except httpx.HTTPError as erro:
        log.warning("acordado: o cutucão falhou: %s", type(erro).__name__)
        return False


def _laco(url: str, parar: threading.Event) -> None:
    espera = INTERVALO_SEGUNDOS
    while not parar.wait(espera):
        espera = INTERVALO_SEGUNDOS if cutucar(url) else NOVA_TENTATIVA_SEGUNDOS


def iniciar() -> threading.Event | None:
    """Começa os cutucões numa thread; o Event devolvido os encerra."""
    url = endereco()
    if not url:
        return None
    parar = threading.Event()
    threading.Thread(target=_laco, args=(url, parar), name="manter-acordado", daemon=True).start()
    print(f"[acordado] cutucando o servidor a cada {INTERVALO_SEGUNDOS // 60} minutos")
    return parar
