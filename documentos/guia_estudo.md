# Guia de estudo e arguição — NetSonda

A apresentação vale 40% da nota e é individual: o professor sorteia quem
explica cada parte (firmware; servidor TCP e protocolo; banco e API; bot e
scripts) e pergunta sobre qualquer parte, inclusive a do colega. Este guia
explica o sistema inteiro em linguagem simples. Estude até conseguir falar
sem ler.

## A história em 30 segundos

"A BitDogLab é uma sonda: de 30 em 30 segundos ela testa serviços da rede —
abre conexão TCP, resolve nome no DNS e faz GET HTTP —, mostra o resultado
nos LEDs e manda tudo para um servidor central por uma conexão TCP que ela
mesma abre. O servidor guarda cada medição no SQLite; quando um serviço
cai, abre um incidente e gera um alerta; quando volta, fecha o incidente
com a duração. O bot do Telegram e o painel não falam com a placa: eles
consultam a API REST do servidor. O bot avisa a queda no celular e aceita
comandos como /status e /historico."

## Parte 1 — Firmware da placa (`placa/main.py`)

- **Configuração:** alvos, Wi-Fi, servidor e token vêm do `config.py`, que
  fica fora do Git porque tem senha.
- **Testes:** `testar_tcp` conecta no host:porta e mede o tempo;
  `testar_dns` usa `socket.getaddrinfo` — se o DNS cair, a resolução falha;
  `testar_http` monta o GET na mão e confere o código (200–399 = ok).
- **Por que não ping?** O MicroPython do Pico W não envia ICMP com
  facilidade (exige socket raw). Testar a porta TCP prova mais: o serviço
  está aceitando conexão, não só a máquina respondendo.
- **LEDs:** um LED da matriz 5×5 por alvo (verde ok, vermelho falha); o LED
  RGB mostra o estado geral. Sem conexão com o servidor, RGB roxo.
- **Buzzer:** toca só na transição ok → falha, não a cada rodada. Botão A
  silencia; quando tudo volta, o alarme rearma sozinho.
- **Envio e reconexão:** um JSON por linha na conexão TCP. Se cair, espera
  2, 4, 8… até 30 s e tenta de novo (backoff), reconectando o Wi-Fi antes.
- **Espera esperta:** entre rodadas, a placa não dorme de olhos fechados:
  ela ouve comandos do servidor, o botão A e o joystick (troca o alvo do
  OLED) com timeout curto de 0,2 s no socket.
- **OLED (extra):** nome, estado e latência do alvo selecionado.

## Parte 2 — Servidor TCP e protocolo (`servidor/servidor.py`)

- **Concorrência:** o servidor aceita conexões num laço e cria **uma thread
  por sonda**. Duas placas enviando ao mesmo instante são atendidas em
  paralelo; nenhuma espera a outra.
- **Protocolo:** JSON por linha. A primeira mensagem é o `ola` com nome e
  token da sonda — token errado, conexão encerrada. Depois vêm as
  `medicao`, e o servidor responde `ack`. Comandos do bot descem pela
  mesma conexão como `comando`, e a placa responde `comando_resultado`.
- **Buffer de linhas:** TCP é fluxo de bytes, não de mensagens: uma
  mensagem pode chegar partida em dois `recv` ou duas juntas num só. Por
  isso o servidor acumula num buffer e só processa linhas completas.
- **NAT:** quem abre a conexão é a placa, então ela funciona atrás de NAT,
  sem IP público nem redirecionamento de porta.
- **Comandos remotos (extra):** o servidor guarda os sockets vivos num
  dicionário `conexoes`; quando o bot pede pela API, ele escreve o comando
  direto no socket daquela sonda.

## Parte 3 — Banco e API (`servidor/banco.py`)

- **Tabelas:** `sondas`, `alvos`, `medicoes`, `incidentes` (+ `eventos` e
  `comandos` de apoio).
- **Incidente:** em `registrar_medicao`, se a medição é falha e não há
  incidente aberto, abre um (início + motivo) e gera o evento de queda. Se
  é sucesso e há incidente aberto, fecha com fim e duração e gera o evento
  de retorno. Medições repetidas no mesmo estado não duplicam incidente.
- **Lock:** todas as escritas passam por um `threading.Lock`. Sem ele, duas
  threads poderiam abrir dois incidentes para a mesma queda.
- **API REST:** `/api/status` (última medição de cada alvo),
  `/api/incidentes` (histórico), `/api/disponibilidade?dias=N`.
- **Disponibilidade:** janela = da primeira medição no período até agora;
  tempo fora = soma dos incidentes dentro da janela;
  `100 × (1 − fora/janela)`. Exemplo: janela de 7 dias = 604800 s; se o
  serviço ficou fora 3600 s no total, disponibilidade ≈ 99,40%.
- **Painel:** página HTML simples que pergunta o estado para
  `/api/status` a cada 3 segundos (fetch + setInterval) e redesenha a
  tabela sem recarregar a página.
- **Banco em funções:** `banco.py` é um conjunto de funções soltas com uma
  conexão global aberta por `banco.abrir(...)`, sem classe — do jeito que
  vimos na disciplina. O servidor chama `banco.registrar_medicao(...)`,
  `banco.status()` etc.
- **API sem framework:** a REST usa o `http.server` da biblioteca padrão,
  sem Flask, para rodar em qualquer PC do laboratório sem instalar nada.

## Parte 4 — Bot e scripts (`bot/`, `ferramentas/`)

- **Bot é cliente da API:** ele não acessa placa nem banco. Consulta
  `/api/status`, `/api/incidentes`, `/api/disponibilidade` e vigia
  `/api/eventos` para alertar queda/retorno sem ninguém pedir.
- **Long polling:** o bot pergunta ao Telegram "tem mensagem nova?" e fica
  esperando a resposta — só conexões de saída. Por isso funciona na rede do
  campus sem IP público nem regra de firewall: ninguém precisa conectar
  nele; ele é quem conecta.
- **Autorização:** só `chat_id` da lista do `.env` usam. Outros são
  ignorados e registrados. Todo comando fica gravado com usuário e horário.
- **Relatório:** `ferramentas/relatorio.py` consulta a API e gera CSV ou HTML
  das últimas 24 h; pronto para o cron.
- **Descoberta (extra):** varre portas comuns numa faixa do laboratório e
  sugere alvos. Só na rede do lab ou em redes da dupla.

## Perguntas prováveis da arguição (com respostas curtas)

1. **Duas placas enviam ao mesmo instante. O que acontece?**
   Cada conexão tem sua thread; as escritas no banco são serializadas pelo
   lock, então não há incidente duplicado nem banco corrompido.
2. **Por que testar a porta TCP em vez de ping?**
   MicroPython no Pico W não faz ICMP fácil (socket raw) e a conexão TCP
   prova que o serviço aceita clientes, que é o que importa.
3. **Onde um incidente é aberto e onde é fechado?**
   Em `banco.py::registrar_medicao`: falha sem incidente aberto → INSERT;
   sucesso com incidente aberto → UPDATE com fim e duração.
4. **Como calcula a disponibilidade de 7 dias?**
   Janela observada menos a soma dos incidentes no período, sobre a janela,
   vezes 100. (Conta no exemplo da Parte 3.)
5. **Por que o bot funciona sem IP público?**
   Long polling: só conexões de saída para o Telegram e para a API local.
6. **Mude o intervalo para 10 s.** (alteração ao vivo)
   Três jeitos: `/intervalo lab1 10` no bot; ou `INTERVALO_S = 10` no
   `config.py` da placa; ou `--intervalo 10` no simulador. Mostre as
   medições chegando mais rápido no painel.
7. **E se o servidor cair?** A placa percebe no envio/na espera, acende o
   RGB roxo e reconecta com backoff quando ele voltar. As medições do
   período sem servidor não são enviadas (limitação conhecida; uma fila
   local na placa seria a melhoria).
8. **E se a placa sumir?** O servidor vigia o último contato; depois de
   2 min gera o evento "sonda sem contato", que o bot entrega.
9. **Onde ficam as senhas?** `.env` no PC e `config.py` na placa, fora do
   Git. O token da placa é conferido na primeira mensagem.
10. **Por que JSON por linha e não HTTP da placa para o servidor?**
    Conexão TCP permanente permite ao servidor mandar comandos para a placa
    a qualquer momento (extra) e evita abrir conexão a cada medição.

## Limitações honestas (falar antes de perguntarem)

- Sem fila offline na placa: medição feita com o servidor fora se perde.
- O token viaja em texto puro na rede local (sem TLS); numa rede real,
  usaria TLS ou VPN.
- A disponibilidade conta a janela a partir da primeira medição do
  período; antes disso, não há como saber o estado.
