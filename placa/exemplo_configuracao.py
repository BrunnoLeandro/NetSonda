# Copie este arquivo para config.py NA PLACA e ajuste os valores.
# O config.py de verdade NÃO vai para o repositório (está no .gitignore),
# porque guarda a senha do Wi-Fi e o token da sonda.

WIFI_SSID = "nome-da-rede-do-laboratorio"
WIFI_SENHA = "senha-do-wifi"

SERVIDOR = "192.168.0.10"   # IP do PC que roda o servidor central
PORTA_SERVIDOR = 9000
SONDA = "lab1"              # nome desta placa
TOKEN = "troque-esta-senha"  # mesmo token cadastrado no .env do servidor

INTERVALO_S = 30            # segundos entre rodadas de testes
TIMEOUT_S = 3               # tempo máximo esperando cada alvo

# Pelo menos 4 alvos, de pelo menos 2 tipos (tcp, dns, http).
# Troque pelos serviços do laboratório / que a dupla controla.
ALVOS = [
    {"nome": "web-lab", "tipo": "tcp", "host": "192.168.0.10", "porta": 8080},
    {"nome": "pagina-lab", "tipo": "http", "url": "http://192.168.0.10:8080/"},
    {"nome": "dns-lab", "tipo": "dns", "host": "servidor.lab"},
    {"nome": "gateway", "tipo": "tcp", "host": "192.168.0.1", "porta": 80},
]

# Ordem física dos LEDs da matriz 5x5 (zigue-zague). Um LED por alvo, na
# ordem da lista ALVOS. Se a sua placa acender espelhado, inverta cada linha.
MAPA_LEDS = [
    0, 1, 2, 3, 4,
    9, 8, 7, 6, 5,
    10, 11, 12, 13, 14,
    19, 18, 17, 16, 15,
    20, 21, 22, 23, 24,
]
