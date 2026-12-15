"""Bot do Telegram do NetSonda.

Regras do enunciado seguidas aqui:
- o bot é apenas um cliente da API REST: não fala com a placa nem com o banco;
- só chat_id autorizados (variável CHAT_IDS_AUTORIZADOS) podem usar;
  mensagens de outros são ignoradas e registradas;
- todo comando fica gravado no banco (via API) com usuário e horário;
- só conexões de saída: ele pergunta ao Telegram de tempos em tempos (long polling). Por isso funciona
  dentro da rede do campus, sem IP público nem regra de firewall.

Variáveis de ambiente (ou .env na raiz):
  TELEGRAM_TOKEN=123456:ABC...        (do @BotFather, fora do repositorio)
  CHAT_IDS_AUTORIZADOS=111111,222222  (chat_id dos integrantes)
  API_NETSONDA=http://127.0.0.1:8000

Comandos: /status /historico [alvo] /disponibilidade [dias] /sondas
Extras:   /testar <sonda> /intervalo <sonda> <seg> /silenciar <sonda>
          /alvo add <sonda> <nome> <tipo> <host> [porta]
          /alvo del <sonda> <nome>
"""

import json
import os
import threading
import time
import urllib.parse
import urllib.request


def carregar_env():
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    caminho = os.path.join(raiz, ".env")
    if os.path.exists(caminho):
        with open(caminho, encoding="utf-8") as arquivo:
            for linha in arquivo:
                linha = linha.strip()
                if linha and not linha.startswith("#") and "=" in linha:
                    chave, valor = linha.split("=", 1)
                    os.environ.setdefault(chave.strip(), valor.strip())


carregar_env()
TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
AUTORIZADOS = {
    int(x) for x in os.environ.get("CHAT_IDS_AUTORIZADOS", "").split(",") if x.strip()
}
API = os.environ.get("API_NETSONDA", "http://127.0.0.1:8000").rstrip("/")
TELEGRAM = f"https://api.telegram.org/bot{TOKEN}"


def api_get(rota):
    with urllib.request.urlopen(API + rota, timeout=10) as resposta:
        return json.loads(resposta.read().decode())


def api_post(rota, dados):
    pedido = urllib.request.Request(
        API + rota,
        data=json.dumps(dados).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(pedido, timeout=10) as resposta:
            return json.loads(resposta.read().decode())
    except urllib.error.HTTPError as erro:
        return json.loads(erro.read().decode() or "{}")


def telegram(metodo, **parametros):
    pedido = urllib.request.Request(
        f"{TELEGRAM}/{metodo}",
        data=urllib.parse.urlencode(parametros).encode(),
        method="POST",
    )
    with urllib.request.urlopen(pedido, timeout=40) as resposta:
        return json.loads(resposta.read().decode())


def enviar(chat_id, texto):
    telegram("sendMessage", chat_id=chat_id, text=texto)


def registrar(usuario, chat_id, comando, autorizado):
    try:
        api_post(
            "/api/bot/registro",
            {"usuario": usuario, "chat_id": chat_id,
             "comando": comando, "autorizado": autorizado},
        )
    except Exception as erro:  # noqa: BLE001 - auditoria não pode derrubar o bot
        print("[bot] falha ao registrar comando:", erro)


# --------------------------------------------------------------- comandos
def cmd_status():
    # /status: mostra se cada alvo está no ar ou fora do ar.
    alvos = api_get("/api/status")["alvos"]
    if not alvos:
        return "Nenhum alvo ainda. A placa já conectou?"
    linhas = ["📡 Estado dos alvos:"]
    for a in alvos:
        icone = "⚪" if a["ok"] is None else ("🟢" if a["ok"] else "🔴")
        lat = f" ({a['latencia_ms']:.0f} ms)" if a["latencia_ms"] is not None else ""
        linhas.append(f"{icone} {a['alvo']} [{a['sonda']}]{lat}")
    return "\n".join(linhas)


def cmd_historico(alvo=None):
    # /historico: últimas quedas registradas no banco.
    rota = "/api/incidentes?limite=10" + (f"&alvo={urllib.parse.quote(alvo)}" if alvo else "")
    incidentes = api_get(rota)["incidentes"]
    if not incidentes:
        return "Nenhuma queda registrada. 🎉"
    linhas = ["🕘 Últimas quedas:"]
    for i in incidentes:
        if i["aberto"]:
            linhas.append(f"🔴 {i['alvo']} caiu em {i['inicio']} e ainda não voltou")
        else:
            minutos = (i["duracao_s"] or 0) / 60
            linhas.append(
                f"• {i['alvo']}: {i['inicio']} → {i['fim']} ({minutos:.1f} min)"
            )
    return "\n".join(linhas)


def cmd_disponibilidade(dias=7):
    # /disponibilidade: percentual de tempo no ar de cada alvo.
    dados = api_get(f"/api/disponibilidade?dias={dias}")["alvos"]
    linhas = [f"📊 Disponibilidade ({dias} dia(s)):"]
    for a in dados:
        pct = a["disponibilidade_pct"]
        linhas.append(
            f"• {a['alvo']} [{a['sonda']}]: "
            + ("sem dados" if pct is None else f"{pct:.2f}% no ar")
        )
    return "\n".join(linhas)


def cmd_sondas():
    sondas = api_get("/api/sondas")["sondas"]
    if not sondas:
        return "Nenhuma sonda conectou ainda."
    return "\n".join(
        f"{'🟢' if s['online'] else '🔴'} {s['nome']} — último contato "
        f"{s['ultima_conexao']}"
        for s in sondas
    )


def comando_para_placa(usuario, chat_id, sonda, comando, args):
    # Manda o comando para a API, que entrega para a placa pelo servidor.
    resultado = api_post(
        "/api/comandos",
        {"sonda": sonda, "comando": comando, "args": args,
         "usuario": usuario, "chat_id": chat_id},
    )
    return ("✅ " if resultado.get("ok") else "⚠️ ") + resultado.get("detalhe", "")


def tratar_comando(usuario, chat_id, texto):
    # Cada comando do Telegram vira uma chamada na API do servidor.
    # O bot nunca fala direto com a placa nem com o banco.
    partes = texto.strip().split()
    if not partes:
        return None
    comando, args = partes[0].lower().split("@")[0], partes[1:]
    if comando == "/status":
        return cmd_status()
    if comando == "/historico":
        return cmd_historico(args[0] if args else None)
    if comando == "/disponibilidade":
        return cmd_disponibilidade(int(args[0]) if args else 7)
    if comando == "/sondas":
        return cmd_sondas()
    if comando == "/testar" and args:
        return comando_para_placa(usuario, chat_id, args[0], "testar", {})
    if comando == "/silenciar" and args:
        return comando_para_placa(usuario, chat_id, args[0], "silenciar", {})
    if comando == "/intervalo" and len(args) >= 2:
        return comando_para_placa(
            usuario, chat_id, args[0], "intervalo", {"segundos": int(args[1])}
        )
    if comando == "/alvo" and len(args) >= 3 and args[0] == "add":
        # /alvo add lab1 web2 tcp 10.28.0.10 80
        dados = {"nome": args[2], "tipo": args[3] if len(args) > 3 else "tcp",
                 "host": args[4] if len(args) > 4 else None,
                 "porta": int(args[5]) if len(args) > 5 else None}
        return comando_para_placa(usuario, chat_id, args[1], "alvo_add", dados)
    if comando == "/alvo" and len(args) >= 3 and args[0] == "del":
        return comando_para_placa(
            usuario, chat_id, args[1], "alvo_del", {"nome": args[2]}
        )
    return (
        "Comandos: /status /historico [alvo] /disponibilidade [dias] /sondas\n"
        "Extras: /testar <sonda> /intervalo <sonda> <seg> /silenciar <sonda>\n"
        "/alvo add <sonda> <nome> <tcp|dns|http> <host> [porta]\n"
        "/alvo del <sonda> <nome>"
    )


# ----------------------------------------------------------------- alertas
def vigiar_eventos():
    # Fica perguntando à API se caiu ou voltou algum alvo. Quando tem
    # evento novo, manda o alerta para todo mundo que está autorizado.
    # Começa do último evento para não repetir alertas antigos.
    ultimo_id = api_get("/api/eventos?desde=0")["ultimo_id"]
    while True:
        try:
            dados = api_get(f"/api/eventos?desde={ultimo_id}")
            for evento in dados["eventos"]:
                ultimo_id = max(ultimo_id, evento["id"])
                for chat_id in AUTORIZADOS:
                    enviar(chat_id, evento["texto"])
        except Exception as erro:  # noqa: BLE001
            print("[bot] erro ao vigiar eventos:", erro)
        time.sleep(3)


def main():
    if not TOKEN or not AUTORIZADOS:
        raise SystemExit(
            "Defina TELEGRAM_TOKEN e CHAT_IDS_AUTORIZADOS no .env (ver exemplo.env)."
        )
    threading.Thread(target=vigiar_eventos, daemon=True).start()
    print("[bot] rodando (perguntando ao Telegram de tempos em tempos; só conexões de saída)")
    offset = None
    while True:
        try:
            parametros = {"timeout": 30}
            if offset is not None:
                parametros["offset"] = offset
            atualizacoes = telegram("getUpdates", **parametros).get("result", [])
        except Exception as erro:  # noqa: BLE001
            print("[bot] erro no getUpdates:", erro)
            time.sleep(5)
            continue
        for atualizacao in atualizacoes:
            offset = atualizacao["update_id"] + 1
            mensagem = atualizacao.get("message") or {}
            chat_id = (mensagem.get("chat") or {}).get("id")
            usuario = (mensagem.get("from") or {}).get("username") or str(chat_id)
            texto = mensagem.get("text", "")
            if chat_id not in AUTORIZADOS:
                # Ignora e registra, como pede o enunciado.
                print(f"[bot] mensagem ignorada de chat não autorizado {chat_id}")
                registrar(usuario, chat_id, texto, autorizado=False)
                continue
            registrar(usuario, chat_id, texto, autorizado=True)
            try:
                resposta = tratar_comando(usuario, chat_id, texto)
            except Exception as erro:  # noqa: BLE001
                resposta = f"Erro ao executar: {erro}"
            if resposta:
                enviar(chat_id, resposta)


if __name__ == "__main__":
    main()
