"""
Senhas das contas: hash com Argon2id e as regras mínimas de uma senha nova.

Argon2id com os parâmetros mínimos que a OWASP recomenda (19 MiB, 2
passadas, 1 thread): caro o bastante para atrapalhar quem tentar adivinhar
senhas a partir de um vazamento do banco, e leve para o plano gratuito do
Render (512 MB). O hash guarda os próprios parâmetros: se eles subirem um
dia, precisa_refazer() avisa no próximo login e o hash é refeito.

A senha em si nunca é gravada nem aparece em log.
"""

import re
import unicodedata

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher(time_cost=2, memory_cost=19_456, parallelism=1, hash_len=32, salt_len=16)

TAMANHO_MINIMO = 8
TAMANHO_MAXIMO = 128

# Senhas que aparecem no topo de qualquer lista de vazamento, mais as óbvias
# para este app. Comparadas depois de tirar números e símbolos das pontas
# ("Senha123!" cai em "senha").
_COMUNS = {
    "senha", "password", "admin", "administrador", "qwerty", "qwertyuiop", "asdfgh",
    "iloveyou", "teamo", "brasil", "flamengo", "corinthians", "palmeiras", "saopaulo",
    "futebol", "amor", "mudar", "mudarsenha", "trocar", "acesso", "entrar", "login",
    "usuario", "user", "root", "teste", "test", "segredo", "secret", "welcome",
    "bemvindo", "dragon", "monkey", "master", "assessor", "assessoria", "financeiro",
    "dinheiro", "abc", "abcdef", "letmein", "football", "baseball", "princess",
}
_SO_NUMEROS_CURTO = re.compile(r"^\d{1,11}$")
_PONTAS = re.compile(r"^[\d\W_]+|[\d\W_]+$")


def gerar_hash(senha: str) -> str:
    return _hasher.hash(senha)


def confere(hash_salvo: str | None, senha: str) -> bool:
    """True se a senha bate com o hash. Hash vazio ou corrompido: False."""
    if not hash_salvo:
        return False
    try:
        return _hasher.verify(hash_salvo, senha)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def precisa_refazer(hash_salvo: str) -> bool:
    try:
        return _hasher.check_needs_rehash(hash_salvo)
    except InvalidHashError:
        return True


# Hash de uma senha qualquer, calculado uma vez: quando o e-mail não existe,
# o login confere contra ele, para a resposta levar o mesmo tempo de uma
# senha errada e não entregar quais e-mails têm conta.
_HASH_FALSO = gerar_hash("senha-que-nao-existe-em-conta-nenhuma")


def gastar_o_mesmo_tempo(senha: str) -> None:
    confere(_HASH_FALSO, senha)


def problema_da_senha(senha: str, email: str = "", nome: str = "") -> str | None:
    """Por que a senha nova não serve (texto para a tela), ou None se serve."""
    if len(senha) < TAMANHO_MINIMO:
        return f"A senha precisa ter pelo menos {TAMANHO_MINIMO} caracteres."
    if len(senha) > TAMANHO_MAXIMO:
        return f"A senha pode ter no máximo {TAMANHO_MAXIMO} caracteres."
    minuscula = unicodedata.normalize("NFKC", senha).lower()
    if len(set(minuscula)) < 4:
        return "A senha repete demais os mesmos caracteres."
    if _SO_NUMEROS_CURTO.match(minuscula):
        return "Uma senha só de números precisa ter 12 dígitos ou mais."
    nucleo = _PONTAS.sub("", minuscula)
    if minuscula in _COMUNS or nucleo in _COMUNS:
        return "Essa senha é muito comum e fácil de adivinhar. Escolha outra."
    local = email.split("@")[0].lower()
    if len(local) >= 3 and local in minuscula:
        return "A senha não pode conter o seu e-mail."
    primeiro_nome = (nome.split() or [""])[0].lower()
    if len(primeiro_nome) >= 4 and minuscula.strip("0123456789!@#$%&*._-") == primeiro_nome:
        return "A senha não pode ser só o seu nome."
    return None
