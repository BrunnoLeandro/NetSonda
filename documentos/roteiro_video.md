# Roteiro do vídeo (até 5 min) e da demonstração ao vivo

O vídeo precisa mostrar o ciclo completo: **derrubar um serviço → matriz
vermelha → alerta no Telegram → incidente registrado na API**.

## Preparação (antes de gravar)

1. PC com o servidor rodando: `python servidor/servidor.py`
2. Serviço de teste no ar: `python -m http.server 8080`
   (e um alvo `tcp`/`http` da placa apontando para ele)
3. Placa conectada, matriz verde, painel aberto em `http://localhost:8000`
4. Bot rodando e celular com o Telegram aberto
5. Simulador como segunda sonda: `python simulador/simulador_placa.py --sonda sim1 --intervalo 5`
6. Intervalo curto para o vídeo não ficar lento: `/intervalo lab1 10` no bot

## Roteiro (tempos aproximados)

- **0:00–0:30 — O que é.** "Este é o NetSonda: a BitDogLab testa serviços
  da rede e avisa no Telegram quando algo cai." Mostrar placa verde,
  painel e `/status` no bot.
- **0:30–1:30 — Arquitetura rápida.** Placa → TCP → servidor → SQLite →
  API → bot/painel. "A placa abre a conexão, então funciona atrás de NAT.
  O bot só faz conexões de saída, por isso funciona sem IP público."
- **1:30–2:30 — A queda.** Derrubar o serviço (`Ctrl+C` no http.server).
  Mostrar: LED do alvo vermelho na matriz, RGB vermelho, buzzer tocando,
  botão A silenciando, alerta chegando no Telegram, painel atualizando
  sozinho a cada 3 segundos.
- **2:30–3:30 — O registro.** Abrir `/api/incidentes` no navegador e
  `/historico` no bot: incidente aberto com início e motivo. Mostrar a
  segunda sonda (simulador) conectada ao mesmo tempo.
- **3:30–4:30 — A volta.** Religar o serviço. Matriz verde, alerta de
  retorno no Telegram com o tempo fora, incidente fechado com duração,
  `/disponibilidade 1` no bot.
- **4:30–5:00 — Extras e fechamento.** Um comando remoto (`/testar lab1`
  ou `/alvo add ...`), o relatório HTML e a frase final com os
  extras feitos.

## Demonstração ao vivo (6 min, professor escolhe o que derrubar)

- Deixe servidor, bot, painel e simulador já rodando antes de chamarem.
- Tenha um serviço descartável seu para derrubar (http.server 8080) e
  saiba religar rápido.
- Se o Wi-Fi do laboratório falhar: mostre o simulador fazendo o mesmo
  ciclo e explique que a placa usa o mesmo protocolo — e tente a placa de
  novo em seguida.
- Cada um dos dois precisa saber explicar as quatro partes (ver
  `guia_estudo.md`): o sorteio é na hora.

## Lista da entrega final (até 17/12, 23h59)

- [ ] Repositório Git público ou com acesso para o professor
- [ ] Commits dos dois integrantes (cada um com a sua conta)
- [ ] README com arquitetura, protocolo, instruções e extras (pronto;
      com o apoio de IA registrado)
- [ ] `.env` e `placa/config.py` fora do repositório (conferir no GitHub)
- [ ] Vídeo de até 5 min seguindo o roteiro acima
- [ ] Link do repositório + vídeo entregues no Moodle (uma entrega por dupla)
