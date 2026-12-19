"""
A rota da tela Perfil.

Só existe escrita: o POST valida o contrato (app.schemas.PerfilRequest),
grava (app.perfil.salvar_perfil) e devolve o perfil gravado — é assim que a
tela confirma o salvamento. Dado inválido nunca chega até aqui: o Pydantic já
recusa antes, com 422.
"""

from fastapi import APIRouter, Request

from app.perfil import salvar_perfil
from app.schemas import PerfilRequest

router = APIRouter(tags=["perfil"])


@router.post("/perfil", response_model=PerfilRequest)
def salvar(requisicao: PerfilRequest, request: Request) -> PerfilRequest:
    """Grava o perfil financeiro da conta logada. Salvar de novo atualiza o
    cadastro por inteiro, inclusive as restrições."""
    perfil = {**requisicao.model_dump(), "user_id": request.state.usuario["id"]}
    salvar_perfil(perfil)
    return PerfilRequest(**perfil)
