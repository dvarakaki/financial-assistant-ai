"""
A rota da tela Perfil.

O GET devolve o que está gravado (o app Android abre o formulário preenchido;
null se a conta nunca cadastrou). O POST valida o contrato (app.schemas.PerfilRequest),
grava (app.perfil.salvar_perfil) e devolve o perfil gravado — é assim que a
tela confirma o salvamento. Dado inválido nunca chega até aqui: o Pydantic já
recusa antes, com 422.
"""

from fastapi import APIRouter, Request

from app.perfil import buscar_perfil_estruturado, salvar_perfil
from app.schemas import PerfilRequest

router = APIRouter(tags=["perfil"])


@router.get("/perfil")
def ler(request: Request) -> dict | None:
    """O perfil da conta logada, ou null."""
    gravado = buscar_perfil_estruturado(request.state.usuario["id"])
    if not gravado:
        return None
    return {campo: gravado.get(campo) for campo in PerfilRequest.model_fields if campo != "user_id"}


@router.post("/perfil", response_model=PerfilRequest)
def salvar(requisicao: PerfilRequest, request: Request) -> PerfilRequest:
    """Grava o perfil financeiro da conta logada. Salvar de novo atualiza o
    cadastro por inteiro, inclusive as restrições."""
    perfil = {**requisicao.model_dump(), "user_id": request.state.usuario["id"]}
    salvar_perfil(perfil)
    return PerfilRequest(**perfil)
