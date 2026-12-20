from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

class ChatRequest(BaseModel):
    """O que o navegador envia no POST /chat."""

    session_id: str = Field(
        ...,
        description="Identifica a conversa (UUID gerado pelo front a cada sessão).",
        examples=["550e8400-e29b-41d4-a716-446655440000"],
    )
    pergunta: str = Field(
        default="",
        description="A mensagem do usuário. Só pode ficar vazia quando vem um print.",
        examples=["gastei 50 reais no mercado hoje"],
    )
    imagem: str | None = Field(
        default=None, min_length=20, max_length=8_000_000,
        description="Print do extrato do banco, como data URL base64 (app/print_chat.py).",
    )

    @model_validator(mode="after")
    def _com_conteudo(self) -> "ChatRequest":
        if not self.pergunta and not self.imagem:
            raise ValueError("Mande uma mensagem ou um print.")
        return self
    
class ChatResponse(BaseModel):
    """O que a api devolve no POST /chat."""
    resposta: str
    agentes_chamados: list[str] = Field(default_factory=list)
    graficos: list[dict] = Field(
        default_factory=list,
        description="Gráficos montados dos dados das tools (formato em app/graficos.py). "
                    "Só vêm junto de resposta aprovada pelo juiz.",
    )
    importacao: dict | None = Field(
        default=None, description="Transações lidas de um print, à espera de confirmação."
    )

class SessionResponse(BaseModel):
    """O que a api devolve nas rotas de ciclo de vida da sessão (iniciar/encerrar)"""
    session_id: str
    resumo: str | None = None


class ConversaResumo(BaseModel):
    """Um item do histórico de conversas (GET /sessions)."""
    session_id: str
    titulo: str = Field(..., description="A primeira mensagem do usuário, encurtada.")
    iniciada_em: datetime
    atualizada_em: datetime
    total_mensagens: int
    resumo: str | None = Field(
        default=None,
        description="Resumo do último trecho encerrado; null se a conversa nunca foi encerrada.",
    )


class MensagemDaConversa(BaseModel):
    """Uma mensagem de uma conversa reaberta pelo histórico."""
    papel: Literal["usuario", "assessor"]
    texto: str
    em: datetime | None = Field(
        default=None, description="Hora da mensagem; null nas gravadas antes do histórico existir."
    )
    rota: str | None = Field(default=None, description="Especialista que respondeu (só do assessor).")
    graficos: list[dict] = Field(default_factory=list)
    importacao: dict | None = None


class ConversaDetalhe(BaseModel):
    """GET /sessions/{session_id}/mensagens. Lista vazia: conversa nova ou de outro usuário."""
    session_id: str
    mensagens: list[MensagemDaConversa]

class PerfilRequest(BaseModel):
    """Contrato com a tela Perfil — o POST /perfil aceita exatamente estes
    campos, e a resposta devolve o mesmo formato (é assim que a tela confirma
    o salvamento)."""

    user_id: str | None = Field(
        default=None,
        description="Ignorado na entrada: o perfil é sempre da conta logada. "
                    "Na resposta, o id dessa conta.",
    )
    renda_mensal: float = Field(
        ..., gt=0, description="Número maior que zero.", examples=[6000]
    )
    gasto_fixo_mensal: float = Field(
        ...,
        ge=0,
        description="Número maior ou igual a zero e menor que a renda mensal.",
        examples=[3800],
    )
    horizonte_meses: int = Field(
        ..., ge=1, le=120, description="Inteiro entre 1 e 120.", examples=[18]
    )
    perfil_investidor: Literal["conservador", "moderado", "arrojado"] = Field(
        ..., examples=["conservador"]
    )
    restricoes: list[str] = Field(
        ...,
        min_length=1,
        max_length=5,
        description="Lista de 1 a 5 frases livres, cada uma independente da outra.",
        examples=[[
            "não quero nada muito arriscado, prefiro dormir tranquilo",
            "preciso deixar uma reserva para consertar o carro",
        ]],
    )

    @model_validator(mode="after")
    def _gasto_menor_que_renda(self) -> "PerfilRequest":
        if self.gasto_fixo_mensal >= self.renda_mensal:
            raise ValueError("gasto_fixo_mensal deve ser menor que renda_mensal.")
        return self


# ---------------------------------------------------------------- quadro do dia
# Contrato com a tela Quadro (quadro.html). Os valores de coluna e etiqueta
# são os mesmos dos CHECK da tabela quadro_cartoes (app/quadro.py).

def _aparar_texto(valor):
    """Espaços nas pontas saem; texto que sobra vazio vira None."""
    if isinstance(valor, str):
        return valor.strip() or None
    return valor


ColunaQuadro = Literal["a_fazer", "fazendo", "aguardando", "feito"]
EtiquetaQuadro = Literal["trabalho", "estudo", "pessoal"]


class CartaoNovo(BaseModel):
    """POST /quadro/cartoes. dia é o dia em que o cartão começa a aparecer."""

    titulo: str = Field(..., min_length=1, max_length=300, examples=["Testar a PR #151 em QA"])
    coluna: ColunaQuadro = "a_fazer"
    etiqueta: EtiquetaQuadro | None = Field(default=None, examples=["trabalho"])
    horario: time | None = Field(default=None, description="Hora do dia (HH:MM), opcional.", examples=["16:00"])
    notas: str | None = Field(default=None, max_length=2000)
    dia: date

    @field_validator("titulo", "notas", mode="before")
    @classmethod
    def _aparar(cls, valor):
        return _aparar_texto(valor)


class CartaoEdicao(BaseModel):
    """PATCH /quadro/cartoes/{id}: só os campos enviados mudam. null apaga
    etiqueta, horário e notas; o título não pode ficar vazio."""

    titulo: str | None = Field(default=None, min_length=1, max_length=300)
    etiqueta: EtiquetaQuadro | None = None
    horario: time | None = None
    notas: str | None = Field(default=None, max_length=2000)
    dia: date | None = None

    @field_validator("titulo", "notas", mode="before")
    @classmethod
    def _aparar(cls, valor):
        return _aparar_texto(valor)

    @model_validator(mode="after")
    def _sem_vazios_obrigatorios(self) -> "CartaoEdicao":
        for campo in ("titulo", "dia"):
            if campo in self.model_fields_set and getattr(self, campo) is None:
                raise ValueError(f"{campo} não pode ficar vazio.")
        return self


class MoverCartao(BaseModel):
    """POST /quadro/cartoes/{id}/mover."""

    coluna: ColunaQuadro
    ordem: list[int] = Field(
        default_factory=list,
        max_length=500,
        description="Ids da coluna de destino, de cima para baixo, já com o cartão no lugar novo.",
    )
    dia_vista: date = Field(..., description="O dia aberto na tela; decide o dia da conclusão.")


class PontoRequest(BaseModel):
    """PUT /quadro/ponto/{dia}. Sem entrada, vale o horário de agora."""

    entrada: time | None = Field(default=None, examples=["14:33"])


class LimparLancamentosRequest(BaseModel):
    """POST /financeiro/lancamentos/limpar (tela Configurações).

    confirmacao precisa ser exatamente "APAGAR" (o que a pessoa digitou na
    janela). ate_id vem do resumo mostrado nela: só some o que já existia
    quando a pessoa viu os números.
    """

    confirmacao: Literal["APAGAR"]
    ate_id: int | None = Field(default=None, ge=1)


# --------------------------------------------------------------- agenda
CorEvento = Literal["azul", "verde", "roxo", "rosa", "laranja", "amarelo", "cinza"]


class EventoNovo(BaseModel):
    """POST /agenda/eventos. Horários no relógio de Brasília, sem fuso
    ("2026-12-16T14:00"). Dia inteiro: fim é a meia-noite do dia seguinte
    ao último (exclusivo); sem fim, vale um dia."""

    titulo: str = Field(..., min_length=1, max_length=200, examples=["Consulta no dentista"])
    inicio: datetime = Field(..., examples=["2026-12-16T14:00"])
    fim: datetime | None = Field(default=None, examples=["2026-12-16T15:00"])
    dia_inteiro: bool = False
    local: str | None = Field(default=None, max_length=200)
    notas: str | None = Field(default=None, max_length=2000)
    cor: CorEvento | None = None

    @field_validator("titulo", "local", "notas", mode="before")
    @classmethod
    def _aparar(cls, valor):
        return _aparar_texto(valor)


class EventoEdicao(BaseModel):
    """PATCH /agenda/eventos/{id}: só os campos enviados mudam. Mandar só o
    início move o evento com a mesma duração. null apaga local, notas e cor."""

    titulo: str | None = Field(default=None, min_length=1, max_length=200)
    inicio: datetime | None = None
    fim: datetime | None = None
    dia_inteiro: bool | None = None
    local: str | None = Field(default=None, max_length=200)
    notas: str | None = Field(default=None, max_length=2000)
    cor: CorEvento | None = None

    @field_validator("titulo", "local", "notas", mode="before")
    @classmethod
    def _aparar(cls, valor):
        return _aparar_texto(valor)

    @model_validator(mode="after")
    def _sem_vazios_obrigatorios(self) -> "EventoEdicao":
        for campo in ("titulo", "inicio", "dia_inteiro"):
            if campo in self.model_fields_set and getattr(self, campo) is None:
                raise ValueError(f"{campo} não pode ficar vazio.")
        return self


class LancamentoNovo(BaseModel):
    """POST /financeiro/lancamentos: um lançamento digitado na tela Extrato."""

    tipo: Literal["entradas", "saidas"]
    valor: float = Field(gt=0, le=1_000_000_000)
    dia: date
    categoria: str | None = Field(default=None, max_length=64)
    descricao: str | None = Field(default=None, max_length=200)
    forma: str | None = Field(default=None, max_length=32)

    @field_validator("categoria", "descricao", "forma", mode="before")
    @classmethod
    def _aparar(cls, valor):
        return _aparar_texto(valor)


class LancamentosLote(BaseModel):
    """POST /financeiro/lancamentos/lote: os lançamentos conferidos de um print."""

    lancamentos: list[LancamentoNovo] = Field(min_length=1, max_length=100)


class ConfirmarPrint(LancamentosLote):
    """POST /chat/print/confirmar: o cartão conferido no chat."""

    session_id: str = Field(min_length=1, max_length=128)
    importacao_id: str = Field(min_length=1, max_length=64)


class PrintExtrato(BaseModel):
    """POST /financeiro/importar-print: a imagem como data URL base64."""

    imagem: str = Field(min_length=20, max_length=8_000_000)


class LancamentoEdicao(BaseModel):
    """PUT /financeiro/lancamentos/{id}: só os campos enviados mudam."""

    tipo: Literal["entradas", "saidas"] | None = None
    valor: float | None = Field(default=None, gt=0, le=1_000_000_000)
    dia: date | None = None
    categoria: str | None = Field(default=None, max_length=64)
    descricao: str | None = Field(default=None, max_length=200)
    forma: str | None = Field(default=None, max_length=32)

    @field_validator("categoria", "descricao", "forma", mode="before")
    @classmethod
    def _aparar(cls, valor):
        return _aparar_texto(valor)

    @model_validator(mode="after")
    def _sem_vazios_obrigatorios(self) -> "LancamentoEdicao":
        for campo in ("tipo", "valor", "dia"):
            if campo in self.model_fields_set and getattr(self, campo) is None:
                raise ValueError(f"{campo} não pode ficar vazio.")
        return self
