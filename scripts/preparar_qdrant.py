"""
Cria no Qdrant as collections que o app espera encontrar prontas.

Rode UMA VEZ num Qdrant novo, antes de scripts.ingest_faq:

    python -m scripts.preparar_qdrant

  - "faq_chunks": trechos do PDF de FAQ (app/tools/faq.py);
  - "memoria_resumos": resumos das conversas encerradas (app/memory.py).

A terceira, "perfil_restricoes", é criada sozinha por app/perfil.py. Rodar de
novo não muda nada: collection que já existe fica como está.
"""

from qdrant_client import models

from app.infra.vectorstore import COLLECTION_FAQ, COLLECTION_MEMORIA, EMBEDDING_DIM, qdrant


def preparar() -> list[str]:
    """Cria o que falta e devolve os nomes das collections criadas."""
    criadas = []
    for nome in (COLLECTION_FAQ, COLLECTION_MEMORIA):
        if qdrant.collection_exists(nome):
            print(f"[qdrant] {nome}: já existe")
            continue
        qdrant.create_collection(
            collection_name=nome,
            vectors_config=models.VectorParams(size=EMBEDDING_DIM, distance=models.Distance.COSINE),
        )
        criadas.append(nome)
        print(f"[qdrant] {nome}: criada")

    # A memória é sempre filtrada por conta; sem este índice o Qdrant recusa o filtro.
    if COLLECTION_MEMORIA in criadas:
        qdrant.create_payload_index(
            collection_name=COLLECTION_MEMORIA,
            field_name="user_id",
            field_schema=models.PayloadSchemaType.KEYWORD,
        )
    return criadas


if __name__ == "__main__":
    preparar()
