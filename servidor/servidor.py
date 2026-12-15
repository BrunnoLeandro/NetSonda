"""Servidor central do NetSonda (somente biblioteca padrão do Python).

Dois servidores rodando ao mesmo tempo, cada um na sua thread:

1. TCP (porta 9000): recebe as sondas/placas. Uma thread por conexão,
   por isso duas ou mais placas são atendidas ao mesmo tempo.
2. HTTP (porta 8000): API REST + painel web.
   O painel consulta a API a cada 3 segundos para se atualizar.

A API usa o http.server da biblioteca padrão, sem Flask, para rodar em
qualquer PC do laboratório sem precisar instalar dependência.

Protocolo placa <-> servidor: uma mensagem JSON por linha (ver README).
A placa abre a conexão, então funciona atrás de NAT, sem IP público.

Configuração por variáveis de ambiente ou arquivo .env na raiz do projeto:
  SONDAS_TOKENS=lab1:token-da-placa,sim1:token-do-simulador
  PORTA_TCP=9000  PORTA_HTTP=8000  BANCO=netsonda.db
"""

import json
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import banco


def carregar_env():
    """Le um .env simples da raiz do projeto, sem sobrescrever o ambiente."""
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
PORTA_TCP = int(os.environ.get("PORTA_TCP", "9000"))
PORTA_HTTP = int(os.environ.get("PORTA_HTTP", "8000"))
CAMINHO_BANCO = os.environ.get("BANCO", "netsonda.db")


def tokens_das_sondas():
    bruto = os.environ.get("SONDAS_TOKENS", "")
    tokens = {}
    for par in bruto.split(","):
        if ":" in par:
            nome, token = par.split(":", 1)
            tokens[nome.strip()] = token.strip()
    if not tokens:
        print(
            "[SERVIDOR] AVISO: SONDAS_TOKENS não definido; usando tokens de desenvolvimento "
            "lab1/lab2/sim1. Defina tokens próprios no .env antes da apresentação."
        )
        tokens = {"lab1": "troque-esta-senha", "lab2": "troque-esta-senha",
                  "sim1": "troque-esta-senha"}
    return tokens


TOKENS = tokens_das_sondas()
banco.abrir(CAMINHO_BANCO)

# Conexões TCP vivas: nome da sonda -> socket. É por aqui que os comandos
# do bot (que chegam pela API REST) são entregues à placa, pela conexão
# que a própria placa abriu. Por isso funciona atrás de NAT.
conexoes = {}
conexoes_lock = threading.Lock()
# Sondas já avisadas de "sem contato", para não repetir o alerta.
sem_contato_avisado = set()


def enviar_json(sock, objeto):
    sock.sendall((json.dumps(objeto, ensure_ascii=False) + "\n").encode("utf-8"))


# --------------------------------------------------------------- servidor TCP
def atender_sonda(sock, endereco):
    sonda = None
    buffer = b""
    try:
        sock.settimeout(120)
        while True:
            dados = sock.recv(4096)
            if not dados:
                break
            buffer += dados
            # Protocolo em linhas: só processa quando a linha está completa.
            while b"\n" in buffer:
                linha, buffer = buffer.split(b"\n", 1)
                if not linha.strip():
                    continue
                try:
                    mensagem = json.loads(linha.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    enviar_json(sock, {"mensagem": "erro", "detalhe": "JSON inválido"})
                    continue
                sonda = tratar_mensagem(sock, sonda, mensagem)
                if sonda is False:  # autenticação recusada: encerra
                    return
    except (OSError, socket.timeout):
        pass
    finally:
        if sonda:
            with conexoes_lock:
                if conexoes.get(sonda) is sock:
                    del conexoes[sonda]
            banco.marcar_sonda(sonda, online=False)
            print(f"[SERVIDOR] sonda {sonda} desconectou ({endereco})")
        try:
            sock.close()
        except OSError:
            pass


def tratar_mensagem(sock, sonda, mensagem):
    tipo = mensagem.get("mensagem")

    if sonda is None:
        # A primeira mensagem tem que ser o "ola" com o token da placa.
        if tipo != "ola":
            enviar_json(sock, {"mensagem": "erro", "detalhe": "envie 'ola' primeiro"})
            return False
        nome = str(mensagem.get("sonda", ""))
        token = str(mensagem.get("token", ""))
        esperado = TOKENS.get(nome)
        if esperado is None or token != esperado:
            print(f"[SERVIDOR] token recusado para a sonda '{nome}'")
            enviar_json(sock, {"mensagem": "erro", "detalhe": "token inválido"})
            return False
        banco.registrar_sonda(nome)
        with conexoes_lock:
            conexoes[nome] = sock
        sem_contato_avisado.discard(nome)
        print(f"[SERVIDOR] sonda {nome} conectada")
        enviar_json(sock, {"mensagem": "bem_vindo", "sonda": nome})
        return nome

    if tipo == "medicao":
        evento = banco.registrar_medicao(sonda, mensagem)
        if evento:
            print(f"[SERVIDOR] {evento['texto']}")
        enviar_json(sock, {"mensagem": "ack", "alvo": mensagem.get("alvo")})
    elif tipo == "ping":
        banco.tocar_sonda(sonda)
        enviar_json(sock, {"mensagem": "pong"})
    elif tipo == "comando_resultado":
        print(f"[SERVIDOR] resultado de comando de {sonda}: {mensagem}")
        banco.registrar_comando(
            "placa", None, str(mensagem.get("comando")),
            mensagem, "executado" if mensagem.get("ok") else "falhou",
            str(mensagem.get("detalhe", "")),
        )
        if mensagem.get("comando") == "alvo_del" and mensagem.get("ok"):
            banco.desativar_alvo(sonda, str(mensagem.get("alvo", "")))
    else:
        enviar_json(sock, {"mensagem": "erro", "detalhe": f"mensagem desconhecida: {tipo}"})
    return sonda


def servidor_tcp():
    escuta = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    escuta.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    escuta.bind(("0.0.0.0", PORTA_TCP))
    escuta.listen(16)
    print(f"[SERVIDOR] aguardando sondas na porta {PORTA_TCP}")
    while True:
        sock, endereco = escuta.accept()
        # Uma thread por sonda: é isso que torna o servidor concorrente,
        # ou seja, ele atende várias placas ao mesmo tempo.
        threading.Thread(
            target=atender_sonda, args=(sock, endereco), daemon=True
        ).start()


def vigia_de_sondas():
    """Avisa (evento p/ o bot) quando uma sonda some por mais de 2 min."""
    while True:
        time.sleep(15)
        for sonda in banco.listar_sondas():
            sem = sonda["segundos_sem_contato"] or 0
            if sem > 120 and sonda["nome"] not in sem_contato_avisado:
                sem_contato_avisado.add(sonda["nome"])
                banco.registrar_evento(
                    "sem_contato", sonda["nome"], None,
                    f"⚠️ sonda {sonda['nome']} sem contato há {int(sem // 60)} min",
                )
            elif sem <= 120:
                sem_contato_avisado.discard(sonda["nome"])


def enviar_comando_para_sonda(sonda, comando, argumentos):
    # O comando do bot não vai direto para a placa: a API recebe,
    # e o servidor entrega aqui, na conexão TCP que já está aberta.
    with conexoes_lock:
        sock = conexoes.get(sonda)
    if sock is None:
        return False, f"sonda {sonda} não está conectada"
    try:
        enviar_json(sock, {"mensagem": "comando", "comando": comando, "args": argumentos})
        return True, "comando entregue à placa"
    except OSError as erro:
        return False, f"falha ao enviar: {erro}"


# ------------------------------------------------------------------ painel
# O painel é uma página simples: o JavaScript pede /api/status a cada
# 3 segundos e redesenha a tabela. Sem biblioteca, só o navegador.
PAINEL_HTML = """<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>NetSonda — painel</title>
<style>
 body{font-family:system-ui,sans-serif;margin:2rem;background:#0f172a;color:#e2e8f0}
 h1{font-size:1.4rem} table{border-collapse:collapse;width:100%}
 td,th{padding:.5rem .75rem;border-bottom:1px solid #334155;text-align:left}
 .ok{color:#4ade80}.falha{color:#f87171}.sem{color:#94a3b8}
</style></head><body>
<h1>NetSonda — estado dos alvos <small id="relogio" class="sem"></small></h1>
<table><thead><tr><th>Sonda</th><th>Alvo</th><th>Tipo</th><th>Estado</th>
<th>Latência</th><th>Última medição</th></tr></thead>
<tbody id="corpo"><tr><td colspan="6">aguardando dados…</td></tr></tbody></table>
<script>
function desenhar(alvos){
  document.getElementById('corpo').innerHTML = alvos.map(a => {
    const estado = a.ok === null ? '<span class="sem">sem dados</span>'
      : a.ok ? '<span class="ok">● no ar</span>' : '<span class="falha">● fora do ar</span>';
    const lat = a.latencia_ms == null ? '—' : a.latencia_ms.toFixed(1) + ' ms';
    return `<tr><td>${a.sonda}</td><td>${a.alvo}</td><td>${a.tipo}</td>` +
           `<td>${estado}</td><td>${lat}</td><td>${a.ultima_medicao || '—'}</td></tr>`;
  }).join('') || '<tr><td colspan="6">nenhum alvo ainda</td></tr>';
  document.getElementById('relogio').textContent =
    'atualizado às ' + new Date().toLocaleTimeString('pt-BR');
}
// O painel pergunta o estado para a API a cada 3 segundos.
function atualizar(){
  fetch('/api/status').then(r => r.json()).then(d => desenhar(d.alvos));
}
atualizar();
setInterval(atualizar, 3000);
</script></body></html>"""


# ----------------------------------------------------------------- HTTP/API
class ManipuladorHTTP(BaseHTTPRequestHandler):
    def log_message(self, formato, *args):  # silencia o log padrão
        pass

    def responder_json(self, objeto, codigo=200):
        corpo = json.dumps(objeto, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        # Cada rota da API só lê do banco e devolve JSON.
        rota = urlparse(self.path)
        parametros = parse_qs(rota.query)
        if rota.path == "/":
            corpo = PAINEL_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
        elif rota.path == "/api/status":
            self.responder_json({"alvos": banco.status()})
        elif rota.path == "/api/incidentes":
            limite = int(parametros.get("limite", ["50"])[0])
            alvo = parametros.get("alvo", [None])[0]
            self.responder_json({"incidentes": banco.incidentes(limite, alvo)})
        elif rota.path == "/api/disponibilidade":
            dias = float(parametros.get("dias", ["1"])[0])
            self.responder_json(
                {"dias": dias, "alvos": banco.disponibilidade(dias)}
            )
        elif rota.path == "/api/sondas":
            self.responder_json({"sondas": banco.listar_sondas()})
        elif rota.path == "/api/eventos":
            desde = int(parametros.get("desde", ["0"])[0])
            self.responder_json(banco.eventos_desde(desde))
        else:
            self.responder_json({"erro": "rota não encontrada"}, 404)

    def do_POST(self):
        # POST é o bot mandando comando ou registro para o servidor.
        rota = urlparse(self.path)
        tamanho = int(self.headers.get("Content-Length", 0))
        corpo = self.rfile.read(tamanho) if tamanho else b""
        try:
            dados = json.loads(corpo.decode("utf-8") or "{}")
        except ValueError:
            return self.responder_json({"erro": "JSON inválido"}, 400)

        if rota.path == "/api/comandos":
            # O bot pede aqui; o servidor entrega a placa pela conexão TCP.
            sonda = str(dados.get("sonda", ""))
            comando = str(dados.get("comando", ""))
            argumentos = dados.get("args", {})
            comando_id = banco.registrar_comando(
                dados.get("usuario"), dados.get("chat_id"),
                comando, argumentos, "recebido",
            )
            entregue, detalhe = enviar_comando_para_sonda(sonda, comando, argumentos)
            banco.atualizar_comando(
                comando_id, "entregue" if entregue else "falhou", detalhe
            )
            return self.responder_json(
                {"ok": entregue, "detalhe": detalhe}, 200 if entregue else 409
            )
        if rota.path == "/api/bot/registro":
            # Auditoria: todo comando do bot fica gravado, inclusive os
            # de usuários não autorizados (que o bot ignora).
            banco.registrar_comando(
                dados.get("usuario"), dados.get("chat_id"),
                str(dados.get("comando", "")), dados.get("args", {}),
                "autorizado" if dados.get("autorizado") else "negado",
            )
            return self.responder_json({"ok": True})
        return self.responder_json({"erro": "rota não encontrada"}, 404)



def main():
    threading.Thread(target=servidor_tcp, daemon=True).start()
    threading.Thread(target=vigia_de_sondas, daemon=True).start()
    http = ThreadingHTTPServer(("0.0.0.0", PORTA_HTTP), ManipuladorHTTP)
    print(f"[SERVIDOR] API REST e painel em http://localhost:{PORTA_HTTP}")
    print("Ctrl+C para encerrar.")
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        print("\nencerrando…")


if __name__ == "__main__":
    main()
