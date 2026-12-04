# Wolf GNOME GUI

Painel local em GJS/GTK 4/libadwaita para controlar o serviço Wolf e acompanhar a GPU NVIDIA.

## Executar

Instale o helper privilegiado uma vez e abra a interface:

```bash
sudo bash ./install-helper.sh
gjs -m app.js
```

Para habilitar a leitura de sessões, aplique separadamente o drop-in Quadlet. Isso reinicia `wolf.service`:

```bash
sudo bash ./enable-wolf-sessions.sh
```

O helper fica ativo apenas enquanto a janela está aberta. Ele permite consultar o estado do `wolf.service`, iniciá-lo/pará-lo e ler erros recentes do journal. Parar o serviço não encerra `podman.socket`.

## Telemetria

A GPU é consultada a cada cinco segundos. As médias são acumuladas localmente em `~/.local/state/wolf-gnome-gui/metrics.json` enquanto a janela está aberta. O filtro atual reconhece processos de jogo terminados em `.exe`; temperatura, potência e VRAM total são métricas da placa inteira e podem incluir outros aplicativos.

A aba **Controle** mostra o serviço, as sessões Moonlight, a GPU e os registros recentes; **Desempenho** mostra as médias por processo e pistas de otimização calculadas a partir dos últimos cinco minutos. As pistas só sugerem ajustes quando há sinais nas métricas e não substituem FPS, frametime ou uso de CPU, que o painel não coleta. A telemetria atual depende de `nvidia-smi`, portanto não cobre GPUs AMD/Intel nem processos de jogos Linux nativos que não terminem em `.exe`.

A API de sessões fica somente no socket Unix `/run/wolf/wolf.sock`, dentro de um diretório acessível apenas ao root. O helper retorna à GUI somente app, cliente e resolução/FPS; não repassa chaves AES nem expõe a API por TCP.
