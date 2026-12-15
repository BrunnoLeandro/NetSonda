"""Extra: descoberta de serviços numa faixa de IPs do laboratório.

Para cada IP da faixa, tenta conectar nas portas mais comuns. Se a
conexão abre, existe um serviço ali — e o programa sugere o alvo pronto
para colar no config.py da placa.

REGRA DO ENUNCIADO: rode somente na faixa de IPs do laboratório ou em
redes que a dupla controla. Nunca varra redes de terceiros.

Exemplo: python ferramentas/descoberta.py 192.168.0.0/28
"""

import ipaddress
import socket
import sys

PORTAS = {22: "ssh", 53: "dns", 80: "http", 443: "https", 8000: "web-alt", 8080: "web"}


def porta_aberta(ip, porta):
    try:
        with socket.create_connection((str(ip), porta), timeout=0.3):
            return True
    except OSError:
        return False


def main():
    if len(sys.argv) != 2:
        print("Uso: python ferramentas/descoberta.py FAIXA_DO_LAB")
        print("Exemplo: python ferramentas/descoberta.py 192.168.0.0/28")
        raise SystemExit(1)
    rede = ipaddress.ip_network(sys.argv[1], strict=False)
    if rede.num_addresses > 256:
        raise SystemExit("Faixa grande demais: use no máximo um /24 do laboratório.")

    encontrados = []
    for ip in rede.hosts():
        for porta in PORTAS:
            if porta_aberta(ip, porta):
                encontrados.append((ip, porta))

    if not encontrados:
        print("Nenhum serviço encontrado nessa faixa.")
        return
    print("Serviços encontrados — sugestões de alvos para o config.py:\n")
    for ip, porta in encontrados:
        nome = f"{PORTAS[porta]}-{str(ip).split('.')[-1]}"
        print(f'    {{"nome": "{nome}", "tipo": "tcp", '
              f'"host": "{ip}", "porta": {porta}}},')


if __name__ == "__main__":
    main()
