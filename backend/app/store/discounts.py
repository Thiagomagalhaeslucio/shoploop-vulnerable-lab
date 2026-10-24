"""Lógica de aplicação de cupons de desconto.

VULN(store-discount-race, avançada): `redeem_discount` segue o padrão
"check-then-act": lê `used_count`/`max_uses` numa consulta e só depois grava
o incremento numa segunda instrução, sem transação atômica nem
`UPDATE ... WHERE used_count < max_uses` que faria a verificação e a escrita
no mesmo passo. Disparando duas requisições de checkout simultâneas para o
mesmo cupom quase esgotado, ambas podem ler "ainda há uso disponível" antes
de qualquer uma delas gravar o incremento, excedendo `max_uses`.
Ver docs/VULNERABILITIES.md -> STORE-03.
"""

from ..db import execute_db, query_db


class DiscountError(Exception):
    pass


def get_discount(code):
    return query_db(
        "SELECT * FROM discount_codes WHERE code = ? AND active = 1", (code,), one=True
    )


def redeem_discount(code, subtotal_cents):
    row = get_discount(code)
    if row is None:
        raise DiscountError("Cupom inválido.")
    if subtotal_cents < row["min_total_cents"]:
        raise DiscountError("Valor mínimo do pedido não atingido para este cupom.")

    # --- janela vulnerável: leitura e escrita não são atômicas ---------
    current_count = query_db(
        "SELECT used_count FROM discount_codes WHERE code = ?", (code,), one=True
    )["used_count"]
    if current_count >= row["max_uses"]:
        raise DiscountError("Este cupom já atingiu o limite de usos.")

    execute_db(
        "UPDATE discount_codes SET used_count = ? WHERE code = ?",
        (current_count + 1, code),
    )
    # --------------------------------------------------------------------

    return row["percent_off"]
