"""Programa da BitDogLab (firmware, o código que roda na placa) — NetSonda (MicroPython).

O que a placa faz, em ciclo:
  1. conecta no Wi-Fi e abre uma conexão TCP com o servidor central;
  2. testa cada alvo da lista (tcp / dns / http) e mede a latência;
  3. mostra o estado: 1 LED da matriz 5x5 por alvo + LED RGB geral;
  4. se um alvo cair (ok -> falha), toca o buzzer (botão A silencia);
  5. envia cada resultado ao servidor, um JSON por linha;
  6. espera o intervalo ouvindo comandos do servidor (extra do bot):
     testar agora, mudar intervalo, adicionar/remover alvo, silenciar;
  7. se a conexão cair, reconecta sozinha com espera crescente.

Pinos da BitDogLab: matriz WS2812 GPIO7; LED RGB 13/11/12 (R/G/B);
buzzer GPIO21; botão A GPIO5; OLED I2C SDA14/SCL15; joystick ADC 26/27.
"""

import json
import socket
import time

import network
import neopixel
from machine import ADC, I2C, PWM, Pin

import config

# ------------------------------------------------------------------ hardware
# Pinos da BitDogLab: matriz de LEDs no GPIO7, LED RGB nos 13/11/12,
# buzzer no 21, botão A no 5, OLED nos 14/15 e joystick nos 26/27.
matriz = neopixel.NeoPixel(Pin(7), 25)
led_r = Pin(13, Pin.OUT)
led_g = Pin(11, Pin.OUT)
led_b = Pin(12, Pin.OUT)
buzzer = PWM(Pin(21))
buzzer.duty_u16(0)
botao_a = Pin(5, Pin.IN, Pin.PULL_UP)
joy_x = ADC(Pin(26))
joy_y = ADC(Pin(27))

VERDE = (0, 40, 0)
VERMELHO = (40, 0, 0)
AMARELO = (40, 30, 0)
APAGADO = (0, 0, 0)

try:  # OLED e extra: se falhar, o resto continua funcionando
    from ssd1306 import SSD1306_I2C

    oled = SSD1306_I2C(128, 64, I2C(1, sda=Pin(14), scl=Pin(15), freq=400000))
except Exception as erro:  # noqa: BLE001
    print("OLED indisponível:", erro)
    oled = None

alvos = list(config.ALVOS)
intervalo = config.INTERVALO_S
estado_anterior = {}     # nome do alvo -> True/False da rodada passada
ultimos = []             # resultados da rodada atual (para o OLED)
selecionado = 0          # alvo mostrado no OLED (joystick troca)
silenciado = False
testar_agora = False


def mostrar_matriz(resultados):
    for i in range(25):
        matriz[i] = APAGADO
    for indice, resultado in enumerate(resultados[:25]):
        matriz[config.MAPA_LEDS[indice]] = VERDE if resultado["ok"] else VERMELHO
    matriz.write()
    # LED RGB = estado geral: verde tudo ok, vermelho algo caiu.
    tudo_ok = all(r["ok"] for r in resultados) if resultados else False
    led_r.value(0 if tudo_ok else 1)
    led_g.value(1 if tudo_ok else 0)
    led_b.value(0)


def tocar_buzzer():
    if silenciado:
        return
    buzzer.freq(880)
    for _ in range(3):
        buzzer.duty_u16(20000)
        time.sleep_ms(150)
        buzzer.duty_u16(0)
        time.sleep_ms(100)


def mostrar_oled():
    if oled is None or not ultimos:
        return
    alvo = ultimos[selecionado % len(ultimos)]
    oled.fill(0)
    oled.text("NetSonda " + config.SONDA, 0, 0)
    oled.text(alvo["alvo"][:16], 0, 20)
    oled.text("OK" if alvo["ok"] else "FORA DO AR", 0, 34)
    lat = alvo["latencia_ms"]
    oled.text(("-- ms" if lat is None else "%.0f ms" % lat), 0, 48)
    oled.show()


# -------------------------------------------------------------------- testes
def testar_tcp(alvo):
    inicio = time.ticks_ms()
    sock = socket.socket()
    sock.settimeout(config.TIMEOUT_S)
    try:
        # getaddrinfo resolve o nome e devolve o endereço pronto p/ connect.
        endereco = socket.getaddrinfo(alvo["host"], alvo["porta"])[0][-1]
        sock.connect(endereco)
        return True, time.ticks_diff(time.ticks_ms(), inicio), "conexão ok"
    except OSError as erro:
        return False, None, "tcp: %s" % erro
    finally:
        sock.close()


def testar_dns(alvo):
    inicio = time.ticks_ms()
    try:
        # Só resolver o nome já testa o DNS: se o servidor DNS cair,
        # getaddrinfo levanta OSError.
        resposta = socket.getaddrinfo(alvo["host"], 53)
        ip = resposta[0][-1][0]
        return True, time.ticks_diff(time.ticks_ms(), inicio), "resolveu para " + ip
    except OSError as erro:
        return False, None, "dns: %s" % erro


def testar_http(alvo):
    # GET manual, sem biblioteca: monta a requisição e lê a 1ª linha.
    url = alvo["url"]
    sem_esquema = url.split("://", 1)[1]
    host_porta, _, caminho = sem_esquema.partition("/")
    caminho = "/" + caminho
    if ":" in host_porta:
        host, porta = host_porta.split(":", 1)
        porta = int(porta)
    else:
        host, porta = host_porta, 80
    inicio = time.ticks_ms()
    sock = socket.socket()
    sock.settimeout(config.TIMEOUT_S)
    try:
        endereco = socket.getaddrinfo(host, porta)[0][-1]
        sock.connect(endereco)
        pedido = "GET %s HTTP/1.0\r\nHost: %s\r\n\r\n" % (caminho, host)
        sock.send(pedido.encode())
        primeira_linha = sock.recv(128).decode().split("\r\n")[0]
        codigo = int(primeira_linha.split()[1])
        latencia = time.ticks_diff(time.ticks_ms(), inicio)
        return 200 <= codigo < 400, latencia, "HTTP %d" % codigo
    except (OSError, ValueError, IndexError) as erro:
        return False, None, "http: %s" % erro
    finally:
        sock.close()


TESTADORES = {"tcp": testar_tcp, "dns": testar_dns, "http": testar_http}


def rodar_testes():
    # Testa um alvo de cada vez e monta a lista de resultados da rodada.
    resultados = []
    for alvo in alvos:
        ok, latencia, detalhe = TESTADORES[alvo["tipo"]](alvo)
        resultados.append(
            {
                "mensagem": "medicao",
                "alvo": alvo["nome"],
                "tipo_alvo": alvo["tipo"],
                "host": alvo.get("host"),
                "porta": alvo.get("porta"),
                "url": alvo.get("url"),
                "ok": ok,
                "latencia_ms": latencia,
                "detalhe": detalhe,
            }
        )
        # Buzzer só quando cai (ok -> falha), não a cada rodada.
        if estado_anterior.get(alvo["nome"], True) and not ok:
            tocar_buzzer()
        estado_anterior[alvo["nome"]] = ok
    return resultados


# --------------------------------------------------------------------- rede
def conectar_wifi():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        print("conectando no Wi-Fi", config.WIFI_SSID)
        wlan.connect(config.WIFI_SSID, config.WIFI_SENHA)
        for _ in range(50):
            if wlan.isconnected():
                break
            time.sleep_ms(200)
    print("Wi-Fi:", wlan.ifconfig()[0] if wlan.isconnected() else "SEM CONEXÃO")
    return wlan


def conectar_servidor():
    # Quem abre a conexão é a placa: ela se apresenta com o "ola" e o token.
    sock = socket.socket()
    sock.settimeout(10)
    endereco = socket.getaddrinfo(config.SERVIDOR, config.PORTA_SERVIDOR)[0][-1]
    sock.connect(endereco)
    ola = {"mensagem": "ola", "sonda": config.SONDA, "token": config.TOKEN}
    sock.send((json.dumps(ola) + "\n").encode())
    resposta = sock.recv(256).decode()
    if "bem_vindo" not in resposta:
        sock.close()
        raise OSError("servidor recusou: " + resposta)
    print("conectado ao servidor central")
    return sock


def aplicar_comando(comando, args):
    """Comandos remotos vindos do bot, entregues pela conexão TCP."""
    global intervalo, silenciado, testar_agora
    if comando == "testar":
        testar_agora = True
        return True, "testando agora"
    if comando == "intervalo":
        intervalo = max(5, int(args.get("segundos", 30)))
        return True, "intervalo agora é %d s" % intervalo
    if comando == "silenciar":
        silenciado = True
        return True, "alarme silenciado"
    if comando == "alvo_add":
        novo = {
            "nome": args["nome"],
            "tipo": args.get("tipo", "tcp"),
            "host": args.get("host"),
            "porta": int(args["porta"]) if args.get("porta") else None,
            "url": args.get("url"),
        }
        alvos[:] = [a for a in alvos if a["nome"] != novo["nome"]] + [novo]
        return True, "alvo %s adicionado" % novo["nome"]
    if comando == "alvo_del":
        antes = len(alvos)
        alvos[:] = [a for a in alvos if a["nome"] != args.get("nome")]
        return len(alvos) < antes, "alvo %s removido" % args.get("nome")
    return False, "comando desconhecido: " + comando


def esperar_ouvindo(sock, segundos):
    # Em vez de só dormir o intervalo inteiro, a placa acorda a cada
    # 0,2 s para ver se chegou comando do servidor, se apertaram o
    # botão A ou se mexeram no joystick. Assim ela responde na hora.
    global silenciado, selecionado
    fim = time.ticks_add(time.ticks_ms(), segundos * 1000)
    buffer = b""
    sock.settimeout(0.2)
    while time.ticks_diff(fim, time.ticks_ms()) > 0 and not testar_agora:
        if botao_a.value() == 0:  # botão A silencia o alarme
            silenciado = True
            buzzer.duty_u16(0)
            print("alarme silenciado pelo botão A")
            time.sleep_ms(300)
        # Joystick para os lados troca o alvo mostrado no OLED.
        eixo = joy_x.read_u16()
        if eixo < 10000 or eixo > 55000:
            selecionado = (selecionado + (1 if eixo > 55000 else -1)) % max(len(ultimos), 1)
            mostrar_oled()
            time.sleep_ms(300)
        try:
            dados = sock.recv(1024)
        except OSError:
            continue  # timeout curto: só volta a checar botão/joystick
        if not dados:
            raise OSError("servidor fechou a conexão")
        buffer += dados
        while b"\n" in buffer:
            linha, buffer = buffer.split(b"\n", 1)
            if not linha.strip():
                continue
            mensagem = json.loads(linha.decode())
            if mensagem.get("mensagem") == "comando":
                ok, detalhe = aplicar_comando(
                    mensagem.get("comando"), mensagem.get("args", {})
                )
                resposta = {
                    "mensagem": "comando_resultado",
                    "comando": mensagem.get("comando"),
                    "alvo": mensagem.get("args", {}).get("nome"),
                    "ok": ok,
                    "detalhe": detalhe,
                }
                sock.send((json.dumps(resposta) + "\n").encode())


def main():
    global ultimos, testar_agora, silenciado
    conectar_wifi()
    espera_reconexao = 2
    while True:
        try:
            sock = conectar_servidor()
            espera_reconexao = 2
            while True:
                ultimos = rodar_testes()
                mostrar_matriz(ultimos)
                mostrar_oled()
                if all(r["ok"] for r in ultimos):
                    silenciado = False  # tudo voltou: rearma o alarme
                for resultado in ultimos:
                    sock.send((json.dumps(resultado) + "\n").encode())
                print("rodada enviada:", [(r["alvo"], r["ok"]) for r in ultimos])
                testar_agora = False
                esperar_ouvindo(sock, intervalo)
        except OSError as erro:
            # Reconexão automática com espera crescente (2, 4, 8... até 30 s).
            print("conexão caiu (%s); tentando de novo em %d s" % (erro, espera_reconexao))
            led_r.value(1)
            led_g.value(0)
            led_b.value(1)  # roxo = sem conexão com o servidor
            time.sleep(espera_reconexao)
            espera_reconexao = min(espera_reconexao * 2, 30)
            conectar_wifi()


main()
