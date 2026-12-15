"""Simulador da BitDogLab para desenvolver sem a placa (PC, Python normal).

Fala exatamente o mesmo protocolo da placa: conecta no servidor TCP,
manda o "ola" com token, testa os alvos e envia um JSON por linha.
Serve como a "segunda conexão" na demonstração do servidor concorrente.

Exemplo:
  python simulador/simulador_placa.py --sonda sim1 --intervalo 5
  python simulador/simulador_placa.py --sonda lab2 --servidor 192.168.0.10
"""

import json
import socket
import sys
import threading
import time
import urllib.request

ALVOS_PADRAO = [
    {"nome": "web-local", "tipo": "tcp", "host": "127.0.0.1", "porta": 8080},
    {"nome": "pagina-local", "tipo": "http", "url": "http://127.0.0.1:8080/"},
    {"nome": "dns-localhost", "tipo": "dns", "host": "localhost"},
    {"nome": "api-netsonda", "tipo": "tcp", "host": "127.0.0.1", "porta": 8000},
]

# Estado do simulador em variáveis simples (sem classe).
alvos = list(ALVOS_PADRAO)
intervalo = 30
sock = None
trava_envio = threading.Lock()
testar_agora = threading.Event()


def testar_tcp(alvo, timeout):
    inicio = time.time()
    try:
        with socket.create_connection((alvo["host"], alvo["porta"]), timeout=timeout):
            return True, (time.time() - inicio) * 1000, "conexão ok"
    except OSError as erro:
        return False, None, f"tcp: {erro}"


def testar_dns(alvo, timeout):
    inicio = time.time()
    try:
        ip = socket.getaddrinfo(alvo["host"], 53)[0][-1][0]
        return True, (time.time() - inicio) * 1000, f"resolveu para {ip}"
    except OSError as erro:
        return False, None, f"dns: {erro}"


def testar_http(alvo, timeout):
    inicio = time.time()
    try:
        with urllib.request.urlopen(alvo["url"], timeout=timeout) as resposta:
            codigo = resposta.status
        return 200 <= codigo < 400, (time.time() - inicio) * 1000, f"HTTP {codigo}"
    except Exception as erro:  # HTTPError também traz o código
        codigo = getattr(erro, "code", None)
        if codigo:
            return False, (time.time() - inicio) * 1000, f"HTTP {codigo}"
        return False, None, f"http: {erro}"


TESTADORES = {"tcp": testar_tcp, "dns": testar_dns, "http": testar_http}


def enviar(objeto):
    """Manda um JSON por linha para o servidor (uma thread de cada vez)."""
    with trava_envio:
        sock.sendall((json.dumps(objeto) + "\n").encode())


def conectar(opcoes):
    """Conecta no servidor e manda o 'ola' com o token, igual a placa."""
    global sock
    sock = socket.create_connection((opcoes["servidor"], opcoes["porta"]), timeout=10)
    enviar({"mensagem": "ola", "sonda": opcoes["sonda"], "token": opcoes["token"]})
    arquivo = sock.makefile("rb")
    resposta = arquivo.readline().decode()
    if "bem_vindo" not in resposta:
        raise OSError(f"servidor recusou: {resposta.strip()}")
    print(f"[sim] {opcoes['sonda']} conectado a {opcoes['servidor']}:{opcoes['porta']}")
    return arquivo


def ouvir_comandos(arquivo):
    """Thread que recebe os comandos remotos do bot e executa."""
    global alvos, intervalo
    for linha in arquivo:
        try:
            mensagem = json.loads(linha.decode())
        except ValueError:
            continue
        if mensagem.get("mensagem") != "comando":
            continue
        comando, args = mensagem.get("comando"), mensagem.get("args", {})
        ok, detalhe = True, "feito"
        if comando == "testar":
            testar_agora.set()
        elif comando == "intervalo":
            intervalo = max(2, int(args.get("segundos", 30)))
            detalhe = f"intervalo agora e {intervalo} s"
        elif comando == "alvo_add":
            novo = {
                "nome": args["nome"], "tipo": args.get("tipo", "tcp"),
                "host": args.get("host"),
                "porta": int(args["porta"]) if args.get("porta") else None,
                "url": args.get("url"),
            }
            alvos = [a for a in alvos if a["nome"] != novo["nome"]] + [novo]
            detalhe = f"alvo {novo['nome']} adicionado"
        elif comando == "alvo_del":
            alvos = [a for a in alvos if a["nome"] != args.get("nome")]
            detalhe = f"alvo {args.get('nome')} removido"
        elif comando == "silenciar":
            detalhe = "alarme silenciado (simulador não tem buzzer)"
        else:
            ok, detalhe = False, f"comando desconhecido: {comando}"
        print(f"[sim] comando {comando}: {detalhe}")
        enviar(
            {"mensagem": "comando_resultado", "comando": comando,
             "alvo": args.get("nome"), "ok": ok, "detalhe": detalhe}
        )


def rodar(opcoes):
    """Laço principal: testa os alvos, envia as medições, espera e repete."""
    global intervalo
    intervalo = opcoes["intervalo"]
    espera = 2
    while True:
        try:
            arquivo = conectar(opcoes)
            espera = 2
            threading.Thread(target=ouvir_comandos, args=(arquivo,), daemon=True).start()
            while True:
                for alvo in list(alvos):
                    ok, latencia, detalhe = TESTADORES[alvo["tipo"]](alvo, opcoes["timeout"])
                    print(f"[sim] {'🟢' if ok else '🔴'} {alvo['nome']}: {detalhe}")
                    enviar(
                        {"mensagem": "medicao", "alvo": alvo["nome"],
                         "tipo_alvo": alvo["tipo"], "host": alvo.get("host"),
                         "porta": alvo.get("porta"), "url": alvo.get("url"),
                         "ok": ok, "latencia_ms": latencia, "detalhe": detalhe}
                    )
                testar_agora.wait(timeout=intervalo)
                testar_agora.clear()
        except OSError as erro:
            print(f"[sim] conexao caiu ({erro}); reconectando em {espera} s")
            time.sleep(espera)
            espera = min(espera * 2, 30)


def ler_argumentos():
    """Lê as opções da linha de comando na mão, com sys.argv."""
    opcoes = {
        "sonda": "sim1", "token": "troque-esta-senha", "servidor": "127.0.0.1",
        "porta": 9000, "intervalo": 30, "timeout": 3.0,
    }
    argumentos = sys.argv[1:]
    i = 0
    while i < len(argumentos):
        opcao = argumentos[i]
        nome = opcao[2:] if opcao.startswith("--") else None
        if nome in opcoes and i + 1 < len(argumentos):
            valor = argumentos[i + 1]
            if nome in ("porta", "intervalo"):
                valor = int(valor)
            elif nome == "timeout":
                valor = float(valor)
            opcoes[nome] = valor
            i += 2
        else:
            print("Uso: python simulador/simulador_placa.py [--sonda NOME] [--token TOKEN]")
            print("     [--servidor IP] [--porta N] [--intervalo SEG] [--timeout SEG]")
            raise SystemExit(1)
    return opcoes


def main():
    rodar(ler_argumentos())


if __name__ == "__main__":
    main()
