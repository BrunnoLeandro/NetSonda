"""Relatório de disponibilidade das últimas 24 h (CSV ou HTML).

Cliente da API REST, como o bot e o painel. Pronto para o cron (agendador de tarefas do Linux):

  # todo dia as 7h, gera o relatório em HTML
  0 7 * * * cd /caminho/NetSonda && python3 ferramentas/relatorio.py --html relatorio.html

Uso manual:
  python ferramentas/relatorio.py                 # CSV na tela
  python ferramentas/relatorio.py --csv rel.csv
  python ferramentas/relatorio.py --html rel.html
"""

import csv
import io
import json
import os
import sys
import urllib.request

API = os.environ.get("API_NETSONDA", "http://127.0.0.1:8000").rstrip("/")


def api_get(rota):
    with urllib.request.urlopen(API + rota, timeout=15) as resposta:
        return json.loads(resposta.read().decode())


def ler_argumentos():
    """Lê as opções da linha de comando na mão, com sys.argv.

    Opções: --csv ARQUIVO, --html ARQUIVO e --dias N (padrão 1).
    Sem opção, o relatório em CSV sai na tela.
    """
    opcoes = {"csv": None, "html": None, "dias": 1.0}
    argumentos = sys.argv[1:]
    i = 0
    while i < len(argumentos):
        opcao = argumentos[i]
        if opcao in ("--csv", "--html", "--dias") and i + 1 < len(argumentos):
            valor = argumentos[i + 1]
            opcoes[opcao[2:]] = float(valor) if opcao == "--dias" else valor
            i += 2
        else:
            print("Uso: python ferramentas/relatorio.py [--csv ARQ] [--html ARQ] [--dias N]")
            raise SystemExit(1)
    return opcoes


def main():
    opcoes = ler_argumentos()
    arquivo_csv = opcoes["csv"]
    arquivo_html = opcoes["html"]
    dias = opcoes["dias"]

    dados = api_get(f"/api/disponibilidade?dias={dias}")["alvos"]
    incidentes = api_get("/api/incidentes?limite=100")["incidentes"]

    if arquivo_html:
        linhas = "".join(
            "<tr>"
            f"<td>{a['sonda']}</td><td>{a['alvo']}</td>"
            f"<td>{a['disponibilidade_pct'] if a['disponibilidade_pct'] is not None else '—'}%</td>"
            f"<td>{a.get('tempo_fora_s', '—')} s</td>"
            f"<td>{a.get('incidentes_no_periodo', '—')}</td>"
            f"<td>{a.get('latencia_media_ms', '—')} ms</td></tr>"
            for a in dados
        )
        html = f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">
<title>NetSonda — relatório de disponibilidade</title></head><body>
<h1>NetSonda — disponibilidade das últimas {dias * 24:.0f} h</h1>
<table border="1" cellspacing="0" cellpadding="6">
<tr><th>Sonda</th><th>Alvo</th><th>Disponibilidade</th><th>Tempo fora</th>
<th>Incidentes</th><th>Latência média</th></tr>{linhas}</table>
</body></html>"""
        with open(arquivo_html, "w", encoding="utf-8") as arquivo:
            arquivo.write(html)
        print(f"relatório HTML gravado em {arquivo_html}")
        return

    saida = io.StringIO()
    escritor = csv.writer(saida)
    escritor.writerow(
        ["sonda", "alvo", "disponibilidade_pct", "tempo_fora_s",
         "incidentes", "medicoes", "latencia_media_ms"]
    )
    for a in dados:
        escritor.writerow(
            [a["sonda"], a["alvo"], a["disponibilidade_pct"],
             a.get("tempo_fora_s"), a.get("incidentes_no_periodo"),
             a.get("medicoes"), a.get("latencia_media_ms")]
        )
    escritor.writerow([])
    escritor.writerow(["incidentes recentes"])
    escritor.writerow(["sonda", "alvo", "inicio", "fim", "duracao_s"])
    for i in incidentes:
        escritor.writerow([i["sonda"], i["alvo"], i["inicio"], i["fim"], i["duracao_s"]])

    if arquivo_csv:
        with open(arquivo_csv, "w", encoding="utf-8", newline="") as arquivo:
            arquivo.write(saida.getvalue())
        print(f"relatório CSV gravado em {arquivo_csv}")
    else:
        sys.stdout.write(saida.getvalue())


if __name__ == "__main__":
    main()
