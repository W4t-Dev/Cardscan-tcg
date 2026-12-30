"""Busca com fallback: edição exata -> nome -> outro jogo.

Caso real que motivou: Igor corrigiu na mão para "Mega Darkrai ex" +
número 120 e tocou Buscar com o jogo ainda em Magic (os exemplos de
Magic estavam na tela). O app respondeu "Carta não encontrada",
embora a carta exista em Pokémon. Nome que existe em algum jogo
nunca deve virar "não encontrada" só porque o seletor estava no
outro jogo ou porque a edição exata não bateu.
"""


def _chamar(modulo, nome, numero=None, total=None, codigo=None):
    """buscar_carta do adaptador, tolerando módulo antigo sem edição."""
    if numero:
        try:
            return modulo.buscar_carta(
                nome, numero=numero, total=total, codigo=codigo
            )
        except TypeError:
            pass  # adaptador antigo em memória: busca pelo nome
    return modulo.buscar_carta(nome)


def buscar_com_fallback(modulo_principal, modulo_reserva, nome,
                        numero=None, total=None, codigo=None):
    """Devolve (carta, usou_reserva); carta None se não existe em nenhum.

    Ordem: edição exata no jogo selecionado; nome no jogo
    selecionado (edição não encontrada não esconde a carta); edição
    exata e nome no outro jogo. Erro de API no jogo selecionado só
    sobe se o outro jogo também não encontrar — e aí sobe o erro
    original, para a interface mostrar "API indisponível" em vez de
    "não encontrada".
    """
    erro_principal = None
    try:
        carta = _chamar(modulo_principal, nome, numero, total, codigo)
    except Exception as erro:  # API fora do ar, timeout etc.
        carta, erro_principal = None, erro
    if carta is not None:
        return carta, False
    if numero:
        # A edição pedida não bateu: mostra a carta pelo nome.
        try:
            carta = _chamar(modulo_principal, nome)
        except Exception as erro:
            erro_principal = erro_principal or erro
            carta = None
        if carta is not None:
            return carta, False
    if modulo_reserva is not None:
        try:
            carta = _chamar(modulo_reserva, nome, numero, total, codigo)
            if carta is None and numero:
                carta = _chamar(modulo_reserva, nome)
        except Exception:
            carta = None
        if carta is not None:
            return carta, True
    if erro_principal is not None:
        raise erro_principal
    return None, False
