"""Banco SQLite do NetSonda.

Tabelas exigidas pelo enunciado: sondas, alvos, medições e incidentes.
Tabelas de apoio: eventos (alertas para o bot) e comandos (auditoria do bot).

São funções soltas, do jeito que vimos na disciplina: uma conexão global
e uma trava (Lock). A trava e importante porque o servidor TCP atende
várias sondas em threads diferentes: sem ela, duas medições simultâneas
poderiam abrir dois incidentes para a mesma queda.
"""

import json
import sqlite3
import threading
import time

# Conexão única com o banco, aberta por abrir() quando o servidor sobe.
conexao = None
trava = threading.Lock()


def abrir(caminho="netsonda.db"):
    """Abre o banco (cria o arquivo se não existir) e cria as tabelas."""
    global conexao
    conexao = sqlite3.connect(caminho, check_same_thread=False)
    conexao.row_factory = sqlite3.Row
    criar_tabelas()


def agora():
    return time.time()


def formatar_hora(ts):
    if ts is None:
        return None
    return time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(ts))


def criar_tabelas():
    with trava, conexao:
        conexao.executescript(
            """
            CREATE TABLE IF NOT EXISTS sondas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL UNIQUE,
                primeira_conexao REAL,
                ultima_conexao REAL,
                online INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS alvos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sonda_id INTEGER NOT NULL REFERENCES sondas(id),
                nome TEXT NOT NULL,
                tipo TEXT NOT NULL,
                host TEXT,
                porta INTEGER,
                url TEXT,
                ativo INTEGER NOT NULL DEFAULT 1,
                UNIQUE (sonda_id, nome)
            );
            CREATE TABLE IF NOT EXISTS medicoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                alvo_id INTEGER NOT NULL REFERENCES alvos(id),
                ts REAL NOT NULL,
                ok INTEGER NOT NULL,
                latencia_ms REAL,
                detalhe TEXT
            );
            CREATE TABLE IF NOT EXISTS incidentes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                alvo_id INTEGER NOT NULL REFERENCES alvos(id),
                inicio REAL NOT NULL,
                fim REAL,
                duracao_s REAL,
                motivo TEXT
            );
            CREATE TABLE IF NOT EXISTS eventos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL NOT NULL,
                tipo TEXT NOT NULL,
                sonda TEXT,
                alvo TEXT,
                texto TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS comandos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL NOT NULL,
                usuario TEXT,
                chat_id TEXT,
                comando TEXT NOT NULL,
                argumentos TEXT,
                status TEXT NOT NULL,
                resultado TEXT
            );
            """
        )

# ---------------------------------------------------------------- sondas
def registrar_sonda(nome):
    ts = agora()
    with trava, conexao:
        conexao.execute(
            """
            INSERT INTO sondas (nome, primeira_conexao, ultima_conexao, online)
            VALUES (?, ?, ?, 1)
            ON CONFLICT(nome) DO UPDATE SET ultima_conexao = excluded.ultima_conexao,
                                            online = 1
            """,
            (nome, ts, ts),
        )
        linha = conexao.execute(
            "SELECT id FROM sondas WHERE nome = ?", (nome,)
        ).fetchone()
    return linha["id"]

def marcar_sonda(nome, online):
    with trava, conexao:
        conexao.execute(
            "UPDATE sondas SET online = ?, ultima_conexao = ? WHERE nome = ?",
            (1 if online else 0, agora(), nome),
        )

def tocar_sonda(nome):
    with trava, conexao:
        conexao.execute(
            "UPDATE sondas SET ultima_conexao = ? WHERE nome = ?",
            (agora(), nome),
        )

def listar_sondas():
    with trava:
        linhas = conexao.execute(
            "SELECT * FROM sondas ORDER BY nome"
        ).fetchall()
    return [
        {
            "nome": l["nome"],
            "online": bool(l["online"]),
            "primeira_conexao": formatar_hora(l["primeira_conexao"]),
            "ultima_conexao": formatar_hora(l["ultima_conexao"]),
            "segundos_sem_contato": round(agora() - l["ultima_conexao"], 1)
            if l["ultima_conexao"]
            else None,
        }
        for l in linhas
    ]

# -------------------------------------------------------------- medições
def registrar_medicao(sonda_nome, medicao):
    """Grava uma medição e abre/fecha incidente se houve mudança de estado.

    Retorna um evento (dict) quando um alvo cai ou volta, ou None.
    """
    ts = agora()
    nome_alvo = str(medicao.get("alvo", "sem-nome"))
    ok = bool(medicao.get("ok"))
    with trava, conexao:
        sonda = conexao.execute(
            "SELECT id FROM sondas WHERE nome = ?", (sonda_nome,)
        ).fetchone()
        if sonda is None:
            return None
        sonda_id = sonda["id"]
        conexao.execute(
            "UPDATE sondas SET ultima_conexao = ?, online = 1 WHERE id = ?",
            (ts, sonda_id),
        )
        conexao.execute(
            """
            INSERT INTO alvos (sonda_id, nome, tipo, host, porta, url, ativo)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            ON CONFLICT(sonda_id, nome) DO UPDATE SET
                tipo = excluded.tipo, host = excluded.host,
                porta = excluded.porta, url = excluded.url, ativo = 1
            """,
            (
                sonda_id,
                nome_alvo,
                str(medicao.get("tipo_alvo", "tcp")),
                medicao.get("host"),
                medicao.get("porta"),
                medicao.get("url"),
            ),
        )
        alvo = conexao.execute(
            "SELECT id FROM alvos WHERE sonda_id = ? AND nome = ?",
            (sonda_id, nome_alvo),
        ).fetchone()
        alvo_id = alvo["id"]

        conexao.execute(
            "INSERT INTO medicoes (alvo_id, ts, ok, latencia_ms, detalhe) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                alvo_id,
                ts,
                1 if ok else 0,
                medicao.get("latencia_ms"),
                str(medicao.get("detalhe", ""))[:300],
            ),
        )

        aberto = conexao.execute(
            "SELECT * FROM incidentes WHERE alvo_id = ? AND fim IS NULL "
            "ORDER BY id DESC LIMIT 1",
            (alvo_id,),
        ).fetchone()

        evento = None
        if not ok and aberto is None:
            # Caiu agora (antes estava ok, ou já começou falhando):
            # abre o incidente, que é o registro da queda no banco.
            conexao.execute(
                "INSERT INTO incidentes (alvo_id, inicio, motivo) VALUES (?, ?, ?)",
                (alvo_id, ts, str(medicao.get("detalhe", "falha"))[:300]),
            )
            texto = (
                f"🔴 {nome_alvo} fora do ar desde "
                f"{time.strftime('%H:%M:%S', time.localtime(ts))} "
                f"(sonda {sonda_nome})"
            )
            evento = gravar_evento("queda", sonda_nome, nome_alvo, texto, ts)
        elif ok and aberto is not None:
            # Voltou agora: fecha o incidente e guarda quanto tempo ficou fora.
            duracao = ts - aberto["inicio"]
            conexao.execute(
                "UPDATE incidentes SET fim = ?, duracao_s = ? WHERE id = ?",
                (ts, duracao, aberto["id"]),
            )
            texto = (
                f"🟢 {nome_alvo} voltou às "
                f"{time.strftime('%H:%M:%S', time.localtime(ts))} "
                f"({duracao_legivel(duracao)} fora, sonda {sonda_nome})"
            )
            evento = gravar_evento("retorno", sonda_nome, nome_alvo, texto, ts)
        return evento

@staticmethod
def duracao_legivel(segundos):
    if segundos < 60:
        return f"{segundos:.0f} s"
    minutos = segundos / 60
    if minutos < 60:
        return f"{minutos:.1f} min"
    return f"{minutos / 60:.1f} h"

def gravar_evento(tipo, sonda, alvo, texto, ts=None):
    ts = ts or agora()
    cursor = conexao.execute(
        "INSERT INTO eventos (ts, tipo, sonda, alvo, texto) VALUES (?, ?, ?, ?, ?)",
        (ts, tipo, sonda, alvo, texto),
    )
    return {"id": cursor.lastrowid, "tipo": tipo, "texto": texto, "ts": ts}

def registrar_evento(tipo, sonda, alvo, texto):
    with trava, conexao:
        return gravar_evento(tipo, sonda, alvo, texto)

def eventos_desde(desde_id):
    # O bot pergunta de tempos em tempos: "tem evento novo depois deste id?"
    with trava:
        linhas = conexao.execute(
            "SELECT * FROM eventos WHERE id > ? ORDER BY id LIMIT 100",
            (desde_id,),
        ).fetchall()
        ultimo = conexao.execute(
            "SELECT COALESCE(MAX(id), 0) AS m FROM eventos"
        ).fetchone()["m"]
    return {
        "ultimo_id": ultimo,
        "eventos": [
            {
                "id": l["id"],
                "tipo": l["tipo"],
                "sonda": l["sonda"],
                "alvo": l["alvo"],
                "texto": l["texto"],
                "quando": formatar_hora(l["ts"]),
            }
            for l in linhas
        ],
    }

# ----------------------------------------------------------------- API
def status():
    # Para cada alvo, pega só a medição mais recente: é o estado atual.
    """Estado atual: última medição de cada alvo ativo."""
    with trava:
        linhas = conexao.execute(
            """
            SELECT s.nome AS sonda, s.online AS sonda_online,
                   a.nome AS alvo, a.tipo, a.host, a.porta, a.url,
                   m.ts, m.ok, m.latencia_ms, m.detalhe
            FROM alvos a
            JOIN sondas s ON s.id = a.sonda_id
            LEFT JOIN medicoes m ON m.id = (
                SELECT id FROM medicoes WHERE alvo_id = a.id
                ORDER BY id DESC LIMIT 1
            )
            WHERE a.ativo = 1
            ORDER BY s.nome, a.nome
            """
        ).fetchall()
    return [
        {
            "sonda": l["sonda"],
            "sonda_online": bool(l["sonda_online"]),
            "alvo": l["alvo"],
            "tipo": l["tipo"],
            "host": l["host"],
            "porta": l["porta"],
            "url": l["url"],
            "ok": bool(l["ok"]) if l["ok"] is not None else None,
            "latencia_ms": l["latencia_ms"],
            "detalhe": l["detalhe"],
            "ultima_medicao": formatar_hora(l["ts"]),
        }
        for l in linhas
    ]

def incidentes(limite=50, alvo=None):
    consulta = """
        SELECT s.nome AS sonda, a.nome AS alvo, i.inicio, i.fim,
               i.duracao_s, i.motivo
        FROM incidentes i
        JOIN alvos a ON a.id = i.alvo_id
        JOIN sondas s ON s.id = a.sonda_id
    """
    parametros = []
    if alvo:
        consulta += " WHERE a.nome LIKE ?"
        parametros.append(f"%{alvo}%")
    consulta += " ORDER BY i.id DESC LIMIT ?"
    parametros.append(int(limite))
    with trava:
        linhas = conexao.execute(consulta, parametros).fetchall()
    return [
        {
            "sonda": l["sonda"],
            "alvo": l["alvo"],
            "inicio": formatar_hora(l["inicio"]),
            "fim": formatar_hora(l["fim"]),
            "duracao_s": round(l["duracao_s"], 1)
            if l["duracao_s"] is not None
            else None,
            "aberto": l["fim"] is None,
            "motivo": l["motivo"],
        }
        for l in linhas
    ]

def disponibilidade(dias=1):
    # Exemplo: janela de 100 min observados e 5 min fora do ar
    # dá 100 * (1 - 5/100) = 95% de disponibilidade.
    """Percentual de tempo no ar por alvo nos últimos N dias.

    Método: janela observada = da primeira medição dentro do período
    até agora. Tempo fora = soma das partes dos incidentes que caem
    dentro da janela. Disponibilidade = 100 * (1 - fora / janela).
    Também devolve a taxa de sucesso das medições, para conferência.
    """
    fim_janela = agora()
    inicio_periodo = fim_janela - float(dias) * 86400
    resultado = []
    with trava:
        alvos = conexao.execute(
            """
            SELECT a.id, a.nome AS alvo, s.nome AS sonda
            FROM alvos a JOIN sondas s ON s.id = a.sonda_id
            WHERE a.ativo = 1 ORDER BY s.nome, a.nome
            """
        ).fetchall()
        for alvo in alvos:
            medicoes = conexao.execute(
                "SELECT COUNT(*) AS total, COALESCE(SUM(ok),0) AS oks, "
                "MIN(ts) AS primeira, AVG(latencia_ms) AS lat_media "
                "FROM medicoes WHERE alvo_id = ? AND ts >= ?",
                (alvo["id"], inicio_periodo),
            ).fetchone()
            if not medicoes["total"]:
                resultado.append(
                    {
                        "sonda": alvo["sonda"],
                        "alvo": alvo["alvo"],
                        "disponibilidade_pct": None,
                        "medicoes": 0,
                        "observacao": "sem medições no período",
                    }
                )
                continue
            inicio_janela = max(inicio_periodo, medicoes["primeira"])
            janela = max(fim_janela - inicio_janela, 1.0)
            incidentes = conexao.execute(
                "SELECT inicio, fim FROM incidentes WHERE alvo_id = ? "
                "AND (fim IS NULL OR fim >= ?) AND inicio <= ?",
                (alvo["id"], inicio_janela, fim_janela),
            ).fetchall()
            tempo_fora = 0.0
            for inc in incidentes:
                comeco = max(inc["inicio"], inicio_janela)
                termino = min(inc["fim"] or fim_janela, fim_janela)
                if termino > comeco:
                    tempo_fora += termino - comeco
            resultado.append(
                {
                    "sonda": alvo["sonda"],
                    "alvo": alvo["alvo"],
                    "disponibilidade_pct": round(
                        100.0 * (1.0 - tempo_fora / janela), 2
                    ),
                    "tempo_fora_s": round(tempo_fora, 1),
                    "janela_observada_s": round(janela, 1),
                    "medicoes": medicoes["total"],
                    "taxa_sucesso_medicoes_pct": round(
                        100.0 * medicoes["oks"] / medicoes["total"], 2
                    ),
                    "latencia_media_ms": round(medicoes["lat_media"], 1)
                    if medicoes["lat_media"] is not None
                    else None,
                    "incidentes_no_periodo": len(incidentes),
                }
            )
    return resultado

# ------------------------------------------------------------- comandos
def registrar_comando(usuario, chat_id, comando, argumentos, status, resultado=""):
    with trava, conexao:
        cursor = conexao.execute(
            "INSERT INTO comandos (ts, usuario, chat_id, comando, argumentos, "
            "status, resultado) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                agora(),
                usuario,
                str(chat_id) if chat_id is not None else None,
                comando,
                json.dumps(argumentos, ensure_ascii=False),
                status,
                resultado,
            ),
        )
    return cursor.lastrowid

def atualizar_comando(comando_id, status, resultado):
    with trava, conexao:
        conexao.execute(
            "UPDATE comandos SET status = ?, resultado = ? WHERE id = ?",
            (status, resultado, comando_id),
        )

def desativar_alvo(sonda_nome, alvo_nome):
    with trava, conexao:
        conexao.execute(
            """
            UPDATE alvos SET ativo = 0 WHERE nome = ? AND sonda_id =
                (SELECT id FROM sondas WHERE nome = ?)
            """,
            (alvo_nome, sonda_nome),
        )
