"""
Leitura de um print do extrato do banco (tela Extrato > Importar print).

O Gemini (que enxerga imagens) lê as últimas transações do print e devolve
cada uma já com o tipo certo: entrada (dinheiro que entrou) ou saída (dinheiro
que saiu). Nada é gravado aqui: a rota devolve a lista, a pessoa confere e
corrige na tela, e só então os lançamentos são criados (lancamentos.criar_varios).

Só o Gemini lê imagem; os modelos do Groq usados no resto do app não, então
aqui não há reserva: se o Gemini falhar, a pessoa vê o erro e tenta de novo.
Cada leitura gasta 1 das chamadas diárias da cota gratuita do Gemini.
"""
from __future__ import annotations

import base64
import binascii
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from langchain_core.messages import HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, Field

from app.config import GEMINI_API_KEY, GEMINI_MODELO

log = logging.getLogger(__name__)

MIMES = {"image/png", "image/jpeg", "image/webp"}
MAX_BYTES = 5 * 1024 * 1024
MAX_LANCAMENTOS = 60


class LeituraInvalida(ValueError):
    """Imagem que não dá para ler (formato, tamanho ou base64). Vira 422."""


class ErroDeLeitura(RuntimeError):
    """O modelo falhou (cota, rede, resposta ilegível). Vira 503."""


class _Transacao(BaseModel):
    tipo: Literal["entradas", "saidas"] = Field(
        description="entradas = dinheiro que ENTROU na conta; saidas = dinheiro que SAIU."
    )
    valor: float = Field(gt=0, description="Valor absoluto em reais, sem sinal. Ex.: 32.5")
    dia: date = Field(description="Dia da transação, AAAA-MM-DD.")
    descricao: str = Field(description="Quem pagou/recebeu ou o que foi, curto. Ex.: Uber, Mercado Zé, Salário.")
    categoria: str = Field(description="Uma das categorias permitidas.")
    forma: str | None = Field(default=None, description="Pix, cartão, boleto, TED... se aparecer; senão null.")


class _Leitura(BaseModel):
    e_extrato: bool = Field(description="false se a imagem não é um extrato/lista de transações bancárias.")
    transacoes: list[_Transacao] = Field(default_factory=list)


_PROMPT = """Você lê prints de extratos bancários brasileiros (Nubank, Itaú, Inter, Bradesco, \
Santander, C6, Mercado Pago, PicPay, Banco do Brasil, Caixa etc.).

Extraia TODAS as transações visíveis, uma por linha do extrato, e classifique cada uma:

- "saidas": dinheiro que saiu. Pistas: valor negativo ou com "-", cor vermelha/escura, \
"compra", "pagamento", "Pix enviado", "transferência enviada", "débito", "saque", "tarifa", \
"boleto", "fatura".
- "entradas": dinheiro que entrou. Pistas: valor positivo ou com "+", cor verde, \
"Pix recebido", "transferência recebida", "depósito", "salário", "rendimento", \
"estorno", "reembolso", "cashback".

Regras:
- valor: sempre positivo, em reais (R$ 1.234,56 vira 1234.56). O sinal vai só em "tipo".
- Ignore saldo do dia, saldo disponível, cabeçalhos e totais: não são transações.
- dia: a data da transação. Prints agrupam por dia ("Hoje", "Ontem", "12 de março"): resolva \
com a data de hoje abaixo. Sem ano visível, use o ano mais recente que não deixe a data no futuro.
- descricao: o nome do estabelecimento ou da pessoa, sem códigos nem ruído ("PIX ENVIADO - Maria \
S" vira "Pix para Maria S").
- categoria: uma destas, exatamente como escrita: {categorias}. Na dúvida, "outros".
- Se a imagem NÃO for um extrato (foto qualquer, tela de outro app), e_extrato = false e \
transacoes vazio.
- Não invente transações que não estão na imagem.

Hoje é {hoje}."""

_modelo = None


def _llm():
    # Sem include_thoughts (o llms.py liga para o chat): aqui a resposta tem de
    # ser só o JSON estruturado.
    global _modelo
    if _modelo is None:
        _modelo = ChatGoogleGenerativeAI(
            api_key=GEMINI_API_KEY, model=GEMINI_MODELO, temperature=0, timeout=60,
            max_retries=3,  # tentativas: o 503 de "alta demanda" costuma passar na seguinte
        ).with_structured_output(_Leitura)
    return _modelo


def _sem_futuro(dia: date, hoje: date) -> date:
    if dia <= hoje:
        return dia
    try:
        return dia.replace(year=dia.year - 1)
    except ValueError:  # 29/02
        return dia.replace(year=dia.year - 1, day=28)


def decodificar(imagem: str) -> tuple[str, bytes]:
    """Aceita um data URL ("data:image/png;base64,...") e devolve (mime, bytes)."""
    cabeca, _, dados = (imagem or "").partition(",")
    if not cabeca.startswith("data:") or ";base64" not in cabeca or not dados:
        raise LeituraInvalida("Não consegui abrir essa imagem. Tente outro print.")
    mime = cabeca[5:].split(";")[0].lower()
    if mime not in MIMES:
        raise LeituraInvalida("Use um print em PNG, JPG ou WebP.")
    try:
        bruto = base64.b64decode(dados, validate=True)
    except (binascii.Error, ValueError):
        raise LeituraInvalida("Não consegui abrir essa imagem. Tente outro print.")
    if len(bruto) > MAX_BYTES:
        raise LeituraInvalida("A imagem é grande demais (máximo 5 MB). Recorte só as transações.")
    return mime, bruto


def ler(mime: str, bruto: bytes, categorias: list[str], hoje: date | None = None,
        observacao: str = "") -> list[dict]:
    """Lê o print e devolve os lançamentos candidatos (dicts no formato de LancamentoNovo,
    com 'dia' em ISO). Lista vazia se não há transações; LeituraInvalida se não é extrato."""
    hoje = hoje or datetime.now(timezone(timedelta(hours=-3))).date()
    permitidas = {c.lower(): c for c in categorias}
    prompt = _PROMPT.format(categorias=", ".join(categorias), hoje=hoje.isoformat())
    if observacao.strip():
        prompt += (
            "\n\nA pessoa mandou este comentário junto do print. Use-o só para decidir quais "
            f"transações extrair e como classificá-las:\n{observacao.strip()[:500]}"
        )
    mensagem = HumanMessage(content=[
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(bruto).decode()}"}},
    ])
    try:
        leitura = _llm().invoke([mensagem])
    except Exception as erro:
        log.exception("print_extrato: o Gemini falhou: %s", erro)
        raise ErroDeLeitura("Não consegui ler o print agora (a cota do modelo pode ter acabado). Tente de novo em instantes.")
    if leitura is None:
        raise ErroDeLeitura("Não consegui entender o print. Tente um mais nítido.")
    if not leitura.e_extrato:
        raise LeituraInvalida("Essa imagem não parece um extrato bancário.")

    saida = []
    for t in leitura.transacoes[:MAX_LANCAMENTOS]:
        saida.append({
            "tipo": t.tipo,
            "valor": round(t.valor, 2),
            # um dia no futuro é leitura errada do ano: puxa para o ano anterior
            "dia": _sem_futuro(t.dia, hoje).isoformat(),
            "descricao": (t.descricao or "").strip()[:200] or None,
            "categoria": permitidas.get((t.categoria or "").strip().lower(), permitidas.get("outros", "outros")),
            "forma": (t.forma or "").strip()[:32] or None,
        })
    return saida
