# NetSonda — monitoramento distribuído de serviços com BitDogLab

Projeto Final de **Programação para Redes** (CST em Redes de Computadores — IFRN),
prof. Ivanilson Junior.

**Dupla:** Brunno Leandro e Katerini Ferreira

A placa BitDogLab testa serviços da rede (TCP, DNS e HTTP), mostra o estado
nos LEDs e no display e envia os resultados a um servidor central. O servidor
guarda o histórico em SQLite, calcula a disponibilidade de cada serviço,
expõe uma API REST e avisa o administrador pelo Telegram quando algo cai
(e quando volta).

> **Apoio utilizado:** ferramentas de IA, conforme permitido pelo enunciado.

## Arquitetura

```
  Placa BitDogLab ──┐
                    ├── TCP 9000 ──► Servidor central (PC)
  Simulador ────────┘                   │
                                        ├── guarda tudo no banco SQLite
                                        └── API REST + painel (HTTP 8000)
                                                  ▲            ▲
                                            Bot do Telegram   Painel no
                                            (só usa a API)    navegador
```

Em palavras simples: a placa testa os serviços e manda os resultados
para o servidor. O servidor guarda no banco e mostra no painel. O bot
pergunta para a API e avisa no Telegram quando algo cai ou volta.

Regras que a arquitetura segue:

- A placa conversa **somente** com o servidor TCP. Bot, painel e ferramentas
  usam a API REST; nenhum deles acessa a placa nem o banco diretamente.
- Quem abre a conexão é a placa, então ela funciona atrás de NAT.
- O bot faz só conexões de saída (consulta periódica no Telegram), então funciona
  dentro da rede do campus, sem IP público nem regra de firewall.

## Como executar

Pré-requisito: Python 3.10+ no PC. **Nenhuma biblioteca externa** — tudo é
biblioteca padrão (a API usa o `http.server`, sem Flask, para rodar em
qualquer PC do laboratório sem instalar dependência). Na placa,
MicroPython para Raspberry Pi Pico W.

### 1. Servidor central

```bash
cp exemplo.env .env      # edite os tokens das sondas e do Telegram
python servidor/servidor.py
```

Sobem duas portas: TCP **9000** (sondas) e HTTP **8000** (API + painel em
`http://localhost:8000`). O painel consulta a API a cada 3 segundos.

### 2. Serviço de teste (para derrubar na demonstração)

```bash
python -m http.server 8080
```

### 3. Simulador (sem placa, ou como segunda sonda)

```bash
python simulador/simulador_placa.py --sonda sim1 --intervalo 5
```

### 4. Placa BitDogLab

1. Rode `python ferramentas/configurar_placa.py` no PC: ele pergunta Wi-Fi,
   IP do servidor e alvos no terminal e gera `placa/config.py` e o `.env`
   com o mesmo token (mínimo 4 alvos, de pelo menos 2 tipos). Ambos ficam
   fora do Git. Se preferir, copie `placa/exemplo_configuracao.py` para
   `placa/config.py` e ajuste na mão.
2. Envie para a placa, pelo Thonny: `placa/main.py`, `placa/config.py` e
   `placa/ssd1306.py`.
3. Reinicie a placa: ela conecta no Wi-Fi, abre o TCP com o servidor e
   começa as rodadas de testes (padrão: a cada 30 s).

### 5. Bot do Telegram

1. Crie o bot com o [@BotFather](https://t.me/BotFather): `/newbot`,
   nome e usuário terminando em `bot`. Ele devolve um token.
2. Rode `python ferramentas/configurar_bot.py` no PC: ele pede o token no
   terminal, confere se funciona, descobre o seu `chat_id` a partir de
   uma mensagem sua para o bot e grava tudo no `.env`.
3. Com o servidor central rodando, ligue o bot:
   `python bot/bot_telegram.py` e teste `/status` no Telegram.

Comandos: `/status`, `/historico [alvo]`, `/disponibilidade [dias]`,
`/sondas` e os extras `/testar <sonda>`, `/intervalo <sonda> <seg>`,
`/silenciar <sonda>`, `/alvo add <sonda> <nome> <tipo> <host> [porta]`,
`/alvo del <sonda> <nome>`. Só `chat_id` autorizados funcionam; os demais
são ignorados e registrados. Todo comando fica gravado no banco.

### 6. Relatório de 24 h (automação)

```bash
python ferramentas/relatorio.py                  # CSV na tela
python ferramentas/relatorio.py --html rel.html  # tabela em HTML
# cron: todo dia às 7h
# 0 7 * * * cd /caminho/NetSonda && python3 ferramentas/relatorio.py --html relatorio.html
```

## Protocolo placa ↔ servidor (JSON por linha, TCP 9000)

Cada mensagem é um objeto JSON terminado em `\n`. A primeira mensagem da
placa identifica a sonda com o token dela; sem token válido, o servidor
encerra a conexão.

**Placa → servidor**

```json
{"mensagem": "ola", "sonda": "lab1", "token": "segredo-da-placa"}
{"mensagem": "medicao", "alvo": "web-lab", "tipo_alvo": "tcp",
 "host": "192.168.0.10", "porta": 8080, "ok": true,
 "latencia_ms": 12.3, "detalhe": "conexão ok"}
{"mensagem": "medicao", "alvo": "dns-lab", "tipo_alvo": "dns",
 "host": "servidor.lab", "ok": false, "latencia_ms": null,
 "detalhe": "dns: [Errno 110] ETIMEDOUT"}
{"mensagem": "ping"}
{"mensagem": "comando_resultado", "comando": "intervalo", "ok": true,
 "detalhe": "intervalo agora é 10 s"}
```

**Servidor → placa**

```json
{"mensagem": "bem_vindo", "sonda": "lab1"}
{"mensagem": "ack", "alvo": "web-lab"}
{"mensagem": "pong"}
{"mensagem": "comando", "comando": "testar", "args": {}}
{"mensagem": "comando", "comando": "intervalo", "args": {"segundos": 10}}
{"mensagem": "comando", "comando": "alvo_add",
 "args": {"nome": "web2", "tipo": "tcp", "host": "10.28.0.10", "porta": 80}}
{"mensagem": "erro", "detalhe": "token inválido"}
```

## API REST (HTTP 8000)

| Rota | O que devolve |
|---|---|
| `GET /` | Painel web (consulta a API a cada 3 s) |
| `GET /api/status` | Estado atual de cada alvo (última medição) |
| `GET /api/incidentes?limite=50&alvo=dns` | Histórico de quedas |
| `GET /api/disponibilidade?dias=7` | % de tempo no ar por alvo |
| `GET /api/sondas` | Sondas, online e último contato |
| `GET /api/eventos?desde=ID` | Alertas novos (usado pelo bot) |
| `POST /api/comandos` | Entrega um comando à placa pela conexão TCP |

**Disponibilidade:** janela observada = da primeira medição no período até
agora; tempo fora = soma das partes dos incidentes dentro da janela;
disponibilidade = `100 × (1 − tempo_fora / janela)`. A resposta também traz
a taxa de sucesso das medições, para conferência.

## Banco de dados (SQLite)

Tabelas do enunciado: `sondas`, `alvos`, `medicoes`, `incidentes`
(início, fim e duração de cada queda). Apoio: `eventos` (alertas para o
bot) e `comandos` (auditoria dos comandos do bot, com usuário e horário).
Um incidente abre na transição ok → falha e fecha na transição falha → ok,
em `servidor/banco.py::registrar_medicao`, sempre dentro de uma trava (lock) para
duas sondas simultâneas não abrirem incidentes duplicados.

## Requisitos e extras implementados

Mínimo (8,0): testes tcp/dns/http a partir do `config.py` (≥4 alvos, ≥2
tipos), intervalo configurável (30 s), matriz 5×5 um LED por alvo + RGB
geral, buzzer na queda com botão A para silenciar, envio por TCP com
reconexão automática, servidor TCP concorrente (thread por sonda),
protocolo JSON documentado, SQLite com as 4 tabelas, API REST com as 3
rotas, bot com alertas de queda/retorno + `/status` + `/historico`,
relatório de 24 h em CSV/HTML pronto para o cron (agendador de tarefas), segredos fora do código
(`.env`/`config.py` fora do Git) e token por placa.

Extras feitos: comandos remotos pelo bot entregues pela conexão TCP —
`/alvo add|del`, `/intervalo`, `/testar`, `/silenciar` (0,5); display OLED
com nome/latência do alvo selecionado pelo joystick (0,25); programa de
descoberta numa faixa de IPs do laboratório (0,25). Total de extras:
cerca de 1,0 ponto.

## Segurança e organização

- Senhas e tokens só no `.env` (servidor/bot) e no `placa/config.py`
  (placa), ambos fora do repositório (`.gitignore`).
- Cada placa se identifica com token próprio na primeira mensagem; o
  servidor confere o token antes de aceitar as medições.
- Testem apenas serviços do laboratório ou controlados pela dupla. O programa
  de descoberta só deve rodar na faixa de IPs do laboratório.
- Histórico de commits dos dois integrantes: _[cada um commita a sua parte;
  não commitar pelo colega]_.

## Estrutura

```
servidor/servidor.py   TCP concorrente + API REST + painel
servidor/banco.py      SQLite, incidentes, disponibilidade, eventos, comandos
placa/main.py          programa da placa (MicroPython)
placa/exemplo_configuracao.py modelo de configuração da placa (copiar p/ config.py)
placa/ssd1306.py       controlador do display OLED
simulador/simulador_placa.py  sonda simulada no PC (mesmo protocolo)
bot/bot_telegram.py    bot (cliente da API REST, consulta periódica)
ferramentas/configurar_placa.py assistente que gera config.py e .env no PC
ferramentas/configurar_bot.py   assistente que configura o bot e o .env
ferramentas/relatorio.py   relatório 24 h CSV/HTML (para o cron, agendador)
ferramentas/descoberta.py  descoberta de serviços no laboratório [extra]
documentos/lista_laboratorio.md  lista para testar a placa no laboratório
```
