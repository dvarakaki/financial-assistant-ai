"""
Redefine a senha de uma conta do chat web, para quem a esqueceu.

O app não manda e-mail, então não há "esqueci minha senha" na tela. Quem
cuida do servidor roda isto com o DATABASE_URL do banco em uso (o do .env,
ou o do Render colado numa variável de ambiente):

    python -m scripts.redefinir_senha pessoa@exemplo.com

A senha nova é pedida no terminal (não aparece nem fica no histórico do
shell). A pessoa sai de todos os aparelhos e entra de novo com ela.
"""

import sys
from getpass import getpass

from app.contas import ContaInvalida, redefinir_senha


def main() -> int:
    if len(sys.argv) != 2:
        print("uso: python -m scripts.redefinir_senha <e-mail da conta>")
        return 2
    email = sys.argv[1]
    senha = getpass("Senha nova: ")
    if senha != getpass("Repita a senha nova: "):
        print("As duas senhas não são iguais. Nada mudou.")
        return 1
    try:
        redefinir_senha(email, senha)
    except LookupError as erro:
        print(erro)
        return 1
    except ContaInvalida as erro:
        print(f"Senha recusada: {erro}")
        return 1
    print("Senha redefinida. As sessões abertas dessa conta foram encerradas.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
