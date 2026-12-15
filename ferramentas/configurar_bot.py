"""Assistente de configuração do bot do Telegram (roda no PC da dupla).

Antes de rodar, crie o bot no Telegram:
  1. Abra o @BotFather e envie /newbot
  2. Escolha o nome (ex.: NetSonda IFRN) e o usuário (ex.: netsonda_ifrn_bot)
  3. O BotFather devolve um token — copie, sem mandar para ninguém

Este programa pede o token no terminal (sem aparecer na tela), confere se
ele funciona, descobre o seu chat_id a partir de uma mensagem que você
manda para o bot e grava tudo no .env (fora do Git).

Uso: python ferramentas/configurar_bot.py
"""

import getpass
import json
import os
import urllib.error
import urllib.parse
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def chamar_telegram(token, metodo, **parametros):
    pedido = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{metodo}",
        data=urllib.parse.urlencode(parametros).encode(),
        method="POST",
    )
    try:
        with urllib.request.urlopen(pedido, timeout=30) as resposta:
            return json.loads(resposta.read().decode())
    except urllib.error.HTTPError:
        # Token errado faz o Telegram responder erro; devolvemos um
        # resultado "não ok" para o programa avisar sem mostrar traceback.
        return {"ok": False}
    except urllib.error.URLError:
        raise SystemExit(
            "Sem conexão com o Telegram. Confira a internet e rode de novo."
        )


def atualizar_env(valores):
    """Grava as chaves no .env preservando as outras linhas."""
    caminho = os.path.join(RAIZ, ".env")
    linhas = []
    if os.path.exists(caminho):
        with open(caminho, encoding="utf-8") as arquivo:
            linhas = [
                linha.rstrip("\n")
                for linha in arquivo
                if not any(linha.startswith(chave + "=") for chave in valores)
            ]
    linhas += [f"{chave}={valor}" for chave, valor in valores.items()]
    with open(caminho, "w", encoding="utf-8") as arquivo:
        arquivo.write("\n".join(linhas) + "\n")


def main():
    print("=== Configuração do bot do Telegram (NetSonda) ===\n")
    token = getpass.getpass("Cole o token do @BotFather (não aparece na tela): ").strip()

    eu = chamar_telegram(token, "getMe")
    if not eu.get("ok"):
        raise SystemExit("Token recusado pelo Telegram. Confira e tente de novo.")
    usuario_bot = eu["result"]["username"]
    print(f"Token OK! Bot encontrado: @{usuario_bot}\n")

    print(f"Agora abra o @{usuario_bot} no Telegram e envie qualquer mensagem")
    print("para ele (ex.: /start). Depois volte aqui e aperte Enter.")
    input()

    atualizacoes = chamar_telegram(token, "getUpdates").get("result", [])
    chats = {}
    for atualizacao in atualizacoes:
        mensagem = atualizacao.get("message") or {}
        chat = mensagem.get("chat") or {}
        if chat.get("id"):
            nome = chat.get("first_name") or chat.get("username") or "sem nome"
            chats[chat["id"]] = nome
    if not chats:
        raise SystemExit(
            "Nenhuma mensagem encontrada. Envie /start para o bot e rode de novo."
        )

    print("\nChats que falaram com o bot:")
    lista = list(chats.items())
    for numero, (chat_id, nome) in enumerate(lista, start=1):
        print(f"  {numero}. {nome} (chat_id {chat_id})")
    escolha = input("Número do seu chat [1]: ").strip() or "1"
    if not escolha.isdigit() or not 1 <= int(escolha) <= len(lista):
        raise SystemExit("Número inválido. Rode de novo e escolha um da lista.")
    meu_chat_id = lista[int(escolha) - 1][0]

    autorizados = [str(meu_chat_id)]
    extra = input(
        "chat_id da Katerini para autorizar também (Enter para pular): "
    ).strip()
    if extra:
        autorizados.append(extra)

    atualizar_env(
        {
            "TELEGRAM_TOKEN": token,
            "CHAT_IDS_AUTORIZADOS": ",".join(autorizados),
        }
    )
    chamar_telegram(
        token, "sendMessage", chat_id=meu_chat_id,
        text="✅ NetSonda conectado! Este chat está autorizado a usar o bot.",
    )
    print("\nPronto! .env atualizado e mensagem de teste enviada.")
    print("Para ligar o bot (com o servidor central rodando):")
    print("  python bot/bot_telegram.py")
    print("Depois teste no Telegram: /status")


if __name__ == "__main__":
    main()
