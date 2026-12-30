package br.com.assessoria.app

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable data class Usuario(val id: String, val nome: String = "", val email: String = "", val dono: Boolean = false)
@Serializable data class Cadastro(val aberto: Boolean = true, val convite: Boolean = false)
@Serializable data class Sessao(val autenticado: Boolean = false, val usuario: Usuario? = null, val cadastro: Cadastro = Cadastro())
@Serializable data class RespostaUsuario(val usuario: Usuario)
@Serializable data class Conta(val usuario: Usuario, @SerialName("sessoes_ativas") val sessoesAtivas: Int = 1)

@Serializable data class Perfil(
    @SerialName("renda_mensal") val renda: Double? = null,
    @SerialName("gasto_fixo_mensal") val gastoFixo: Double? = null,
    @SerialName("horizonte_meses") val horizonte: Int? = null,
    @SerialName("perfil_investidor") val investidor: String? = null,
    val restricoes: List<String>? = null,
)

// ---------------------------------------------------------------- conversa
@Serializable data class ConversaResumo(
    @SerialName("session_id") val id: String, val titulo: String = "",
    @SerialName("atualizada_em") val atualizadaEm: String = "", @SerialName("total_mensagens") val total: Int = 0,
)
@Serializable data class MensagemGuardada(
    val papel: String, val texto: String = "", val em: String? = null, val rota: String? = null,
    val graficos: List<Grafico> = emptyList(), val importacao: Importacao? = null,
)
@Serializable data class ConversaDetalhe(@SerialName("session_id") val id: String, val mensagens: List<MensagemGuardada> = emptyList())
@Serializable data class Importacao(val id: String = "", val estado: String = "pendente", val itens: List<ItemLido> = emptyList())
@Serializable data class ItemLido(
    val tipo: String, val valor: Double, val dia: String, val descricao: String? = null,
    val categoria: String? = null, val forma: String? = null, val repetido: Boolean = false,
)
@Serializable data class LancamentosLidos(val lancamentos: List<ItemLido> = emptyList())

@Serializable data class Serie(val chave: String = "", val nome: String = "", val valores: List<Double?> = emptyList())   // null: dia que ainda não chegou
@Serializable data class Total(val nome: String = "", val valor: Double = 0.0)
@Serializable data class Grafico(
    val forma: String = "", val titulo: String = "", val subtitulo: String = "",
    val rotulos: List<String> = emptyList(), @SerialName("rotulos_longos") val longos: List<String> = emptyList(),
    val series: List<Serie> = emptyList(), val totais: List<Total> = emptyList(),
)

// ---------------------------------------------------------------- finanças
@Serializable data class Lancamento(
    val id: Long, val dia: String, val tipo: String = "saidas", val valor: Double = 0.0,
    val categoria: String? = null, val descricao: String? = null, val forma: String? = null,
)
@Serializable data class DiaDoExtrato(val dia: String, @SerialName("saldo_ao_fim") val saldo: Double? = null)
@Serializable data class Extrato(
    val total: Int = 0, val entradas: Double = 0.0, val saidas: Double = 0.0, val saldo: Double = 0.0,
    val pagina: Int = 1, @SerialName("tem_mais") val temMais: Boolean = false,
    val lancamentos: List<Lancamento> = emptyList(), val dias: List<DiaDoExtrato> = emptyList(),
    val categorias: List<String> = emptyList(),
)
@Serializable data class Categorias(val categorias: List<String> = emptyList())
@Serializable data class ResumoLancamentos(
    val quantidade: Int = 0, val entradas: Double = 0.0, val saidas: Double = 0.0, @SerialName("maior_id") val maiorId: Long? = null,
)

@Serializable data class Painel(
    val mes: String, val rotulo: String = "", val atual: Boolean = false,
    val entradas: Double = 0.0, val saidas: Double = 0.0, val saldo: Double = 0.0, val lancamentos: Int = 0,
    @SerialName("taxa_de_economia") val economia: Double? = null, @SerialName("media_diaria") val media: Double? = null,
    val projecao: Double? = null, @SerialName("maior_dia") val maiorDia: MaiorDia? = null,
    val anterior: MesAnterior? = null, val categorias: List<GastoCategoria> = emptyList(),
    @SerialName("maiores_gastos") val maiores: List<Lancamento> = emptyList(),
    val limites: List<Limite> = emptyList(), val metas: List<Meta> = emptyList(),
    val graficos: GraficosDoPainel = GraficosDoPainel(), val analises: Analises = Analises(),
    val historico: Historico = Historico(), @SerialName("mes_atual") val mesAtual: String = "",
)
@Serializable data class MaiorDia(val dia: String, val valor: Double = 0.0)
@Serializable data class MesAnterior(@SerialName("nome_do_mes") val nome: String = "", val trecho: String = "", val entradas: Double = 0.0, val saidas: Double = 0.0)
@Serializable data class GastoCategoria(val nome: String, val valor: Double = 0.0, val lancamentos: Int = 0, val anterior: Double = 0.0, val parte: Double = 0.0)
@Serializable data class Limite(
    val id: Long, val nome: String = "", val limite: Double = 0.0, val gasto: Double = 0.0, val restante: Double = 0.0,
    val percentual: Double = 0.0, val status: String = "ok", @SerialName("pode_gastar_por_dia") val porDia: Double? = null,
)
@Serializable data class Meta(
    val id: Long, val titulo: String = "", @SerialName("valor_alvo") val alvo: Double? = null, val guardado: Double = 0.0,
    val percentual: Double? = null, val prazo: String? = null, val atingida: Boolean = false,
    @SerialName("por_mes_para_cumprir_o_prazo") val porMes: Double? = null,
)
@Serializable data class GraficosDoPainel(@SerialName("por_dia") val porDia: Grafico? = null, @SerialName("por_mes") val porMes: Grafico? = null)
@Serializable data class Analises(
    val fluxo: Grafico? = null, @SerialName("dia_da_semana") val diaDaSemana: Grafico? = null,
    val origens: Origens? = null, val repetidos: List<Repetido> = emptyList(), val faixas: List<Faixa> = emptyList(),
    @SerialName("mes_a_mes") val mesAMes: MesAMes? = null,
)
@Serializable data class Origens(val itens: List<Origem> = emptyList())
@Serializable data class Origem(val descricao: String? = null, val categoria: String? = null, val valor: Double = 0.0, val dia: String = "", val parte: Double = 0.0)
@Serializable data class Repetido(val nome: String = "", val categoria: String? = null, val vezes: Int = 0, val total: Double = 0.0, val media: Double = 0.0)
@Serializable data class Faixa(val rotulo: String = "", val quantidade: Int = 0, val valor: Double = 0.0, val parte: Double = 0.0)
@Serializable data class MesAMes(val linhas: List<LinhaDoMes> = emptyList())
@Serializable data class LinhaDoMes(val mes: String, val rotulo: String = "", val entradas: Double = 0.0, val saidas: Double = 0.0, val sobrou: Double = 0.0)
@Serializable data class Historico(val saldo: Double? = null, @SerialName("primeiro_mes") val primeiroMes: String? = null)

// ---------------------------------------------------------------- quadro e agenda
@Serializable data class Cartao(
    val id: Long, val titulo: String = "", val notas: String? = null, val coluna: String = "a_fazer",
    val etiqueta: String? = null, val horario: String? = null, val dia: String = "", val posicao: Double = 0.0,
)
@Serializable data class Compromisso(val id: String = "", val titulo: String = "", val inicio: String? = null, val fim: String? = null, val local: String? = null)
@Serializable data class Quadro(
    val data: String, val hoje: String = "", val cartoes: List<Cartao> = emptyList(), val ponto: String? = null,
    val compromissos: List<Compromisso> = emptyList(), @SerialName("aviso_compromissos") val aviso: String? = null,
)
@Serializable data class Evento(
    val id: String, val titulo: String = "", val inicio: String, val fim: String? = null,
    @SerialName("sem_fim") val semFim: Boolean = false, @SerialName("dia_inteiro") val diaInteiro: Boolean = false,
    val local: String? = null, val notas: String? = null, val cor: String? = null, val origem: String? = null,
    val editavel: Boolean = false, val convidados: Int = 0, val recorrente: Boolean = false, val link: String? = null,
)
@Serializable data class EstadoGoogle(
    val conectado: Boolean = false, val email: String? = null, val situacao: String? = null,
    val pendentes: Int = 0, @SerialName("ultimo_erro") val ultimoErro: String? = null, val erro: String? = null,
)
@Serializable data class Agenda(val de: String = "", val ate: String = "", val hoje: String = "", val eventos: List<Evento> = emptyList(), val google: EstadoGoogle = EstadoGoogle())
