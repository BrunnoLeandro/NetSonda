# Lista do laboratório — testar a BitDogLab real

A placa fica no laboratório, então o teste real acontece lá. Este roteiro
é para não perder tempo na aula: siga na ordem e marque cada item.

## Antes de sair de casa

- [ ] Projeto NetSonda no pendrive/notebook (pasta completa, não só o zip)
- [ ] Python instalado no notebook e testado: `python --version`
- [ ] Thonny instalado
- [ ] Bot do Telegram já criado e `.env` preenchido (token e chat_id)
- [ ] Celular carregado para gravar o vídeo e receber os alertas

## Ao chegar no laboratório

1. **Descubra a rede:** nome (SSID) e senha do Wi-Fi do laboratório.
   Precisa ser **2,4 GHz** — o Pico W não conecta em 5 GHz. Se a rede do
   lab for só cabeada ou tiver login por portal, pergunte ao professor
   qual rede as placas devem usar.
2. **Conecte o notebook nessa mesma rede** e descubra o IP dele:
   - Windows: `ipconfig` → endereço IPv4 do adaptador Wi-Fi
   - Linux: `ip addr` → endereço da interface sem fio
3. **Configure:** `python ferramentas/configurar_placa.py`
   (ele pergunta Wi-Fi, IP do servidor e alvos, e gera `placa/config.py`
   e `.env` com o mesmo token; a senha é digitada só no terminal).
4. **Suba o servidor e o serviço de teste** (dois terminais):
   - `python servidor/servidor.py`
   - `python -m http.server 8080`
   - Se o Windows perguntar sobre o firewall, permita o Python na rede
     privada — sem isso a placa não alcança as portas 8000/9000.
5. **Confira o painel** em `http://IP-do-notebook:8000` (ainda sem alvos).
6. **Envie os arquivos para a placa pelo Thonny:**
   - Interpretador: MicroPython (Raspberry Pi Pico), porta da placa
   - Arquivos → enviar para o dispositivo: `placa/main.py`,
     `placa/config.py`, `placa/ssd1306.py`
7. **Reinicie a placa** e observe o console do Thonny. O esperado:
   ```
   conectando no Wi-Fi <rede>
   Wi-Fi: 192.168.x.x
   conectado ao servidor central
   rodada enviada: [('web-lab', True), ('pagina-lab', True), ...]
   ```
8. **Confira tudo junto:** matriz com LEDs verdes, RGB verde, OLED com o
   alvo, painel mostrando os 4 alvos, `/status` no bot respondendo.
9. **Teste a queda:** derrube o `http.server` (Ctrl+C), veja LED vermelho,
   buzzer, alerta no Telegram e incidente no painel/API. Religue e veja
   o alerta de retorno. Botão A silencia o buzzer.
10. **Grave o vídeo** seguindo `roteiro_video.md` enquanto
    está tudo funcionando — não deixe para depois.

## Se algo der errado

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| `Wi-Fi: SEM CONEXAO` | Rede 5 GHz, senha errada ou portal de login | Confirmar rede 2,4 GHz e senha com o professor |
| Conecta no Wi-Fi mas não no servidor | IP do servidor mudou (DHCP) ou firewall | Conferir o IP atual do notebook e rodar o configurador de novo; permitir o Python no firewall |
| `token invalido` | Token da placa ≠ token do `.env` | Rodar `configurar_placa.py` de novo e reenviar o `config.py` |
| LEDs na ordem trocada/espelhada | Mapa da matriz diferente | Ajustar `MAPA_LEDS` no `config.py` (inverter cada linha) |
| OLED apagado | Biblioteca/endereço I2C | O resto funciona sem OLED; conferir cabos e tentar de novo |
| Alvo `gateway` sempre vermelho | Roteador não aceita TCP na porta 80 | Trocar o alvo por outro serviço do lab no configurador |
| Placa conecta e cai toda hora | Sinal fraco ou rede com isolamento de clientes | Aproximar do roteador; se a rede isola clientes, usar o notebook como ponto de acesso |

## Plano B

Se a rede do laboratório impedir placa ↔ notebook, rode o simulador como
segunda sonda (`python simulador/simulador_placa.py --sonda sim1 --intervalo 5`)
e mostre o ciclo completo com ele, explicando que a placa usa o mesmo
protocolo. Depois tente a placa de novo com a rede que o professor indicar.
