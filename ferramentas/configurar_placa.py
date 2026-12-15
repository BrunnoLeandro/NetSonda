"""Assistente de configuração da placa real (roda no PC da dupla).

Pergunta Wi-Fi, IP do servidor e alvos no terminal e gera:
  - placa/config.py  (vai para a placa pelo Thonny; fora do Git)
  - .env             (token da sonda igual ao da placa; fora do Git)

A senha do Wi-Fi é digitada com getpass (não aparece na tela) e nunca
sai deste computador. Não mande senha nem token por chat/mensagem.

Uso: python ferramentas/configurar_placa.py
"""

import getpass
import os
import secrets
import socket

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ip_local_sugerido():
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))  # só escolhe a interface; nada é enviado
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except OSError:
        return "192.168.0.10"


def perguntar(rotulo, padrao=""):
    resposta = input(f"{rotulo}" + (f" [{padrao}]" if padrao else "") + ": ").strip()
    return resposta or padrao


def main():
    print("=== Configuração da BitDogLab (NetSonda) ===\n")
    ssid = perguntar("Nome da rede Wi-Fi (2,4 GHz) que a placa vai usar")
    senha = getpass.getpass("Senha do Wi-Fi (não aparece na tela): ")
    servidor = perguntar("IP do PC que roda o servidor central", ip_local_sugerido())
    sonda = perguntar("Nome desta sonda", "lab1")
    intervalo = perguntar("Intervalo entre testes, em segundos", "30")
    gateway = ".".join(servidor.split(".")[:3]) + ".1"
    gateway = perguntar("IP do gateway/roteador (alvo tcp)", gateway)
    nome_dns = perguntar("Nome para o teste de DNS", "example.com")
    token = secrets.token_hex(16)

    alvos = [
        {"nome": "web-lab", "tipo": "tcp", "host": servidor, "porta": 8080},
        {"nome": "pagina-lab", "tipo": "http", "url": f"http://{servidor}:8080/"},
        {"nome": "dns", "tipo": "dns", "host": nome_dns},
        {"nome": "gateway", "tipo": "tcp", "host": gateway, "porta": 80},
    ]
    linhas_alvos = ",\n    ".join(repr(alvo) for alvo in alvos)
    config = f'''# Gerado por ferramentas/configurar_placa.py — NÃO vai para o Git.
WIFI_SSID = {ssid!r}
WIFI_SENHA = {senha!r}

SERVIDOR = {servidor!r}
PORTA_SERVIDOR = 9000
SONDA = {sonda!r}
TOKEN = {token!r}

INTERVALO_S = {int(intervalo)}
TIMEOUT_S = 3

ALVOS = [
    {linhas_alvos},
]

MAPA_LEDS = [
    0, 1, 2, 3, 4,
    9, 8, 7, 6, 5,
    10, 11, 12, 13, 14,
    19, 18, 17, 16, 15,
    20, 21, 22, 23, 24,
]
'''
    caminho_config = os.path.join(RAIZ, "placa", "config.py")
    with open(caminho_config, "w", encoding="utf-8") as arquivo:
        arquivo.write(config)

    # Atualiza o .env preservando as outras linhas (Telegram etc.).
    caminho_env = os.path.join(RAIZ, ".env")
    linhas = []
    if os.path.exists(caminho_env):
        with open(caminho_env, encoding="utf-8") as arquivo:
            linhas = [l.rstrip("\n") for l in arquivo
                      if not l.startswith("SONDAS_TOKENS=")]
    linhas.append(f"SONDAS_TOKENS={sonda}:{token},sim1:{token}")
    with open(caminho_env, "w", encoding="utf-8") as arquivo:
        arquivo.write("\n".join(linhas) + "\n")

    print("\nPronto! Gerados placa/config.py e .env (ambos fora do Git).")
    print("Próximos passos:")
    print("  1. No PC:  python servidor/servidor.py")
    print("  2. No PC:  python -m http.server 8080   (serviço de teste)")
    print("  3. No Thonny, envie para a placa: placa/main.py,")
    print("     placa/config.py e placa/ssd1306.py")
    print("  4. Reinicie a placa e confira o painel em "
          f"http://{servidor}:8000")


if __name__ == "__main__":
    main()
