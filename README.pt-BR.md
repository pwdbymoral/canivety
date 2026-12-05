# Canivety: caixa de ferramentas modular para Linux, no estilo PowerToys (GTK4 + libadwaita)

[![Licença: GPL-3.0](https://img.shields.io/badge/licen%C3%A7a-GPL--3.0-blue.svg)](LICENSE)
![Plataforma: Linux](https://img.shields.io/badge/plataforma-Linux-lightgrey.svg)
![GTK4 + libadwaita](https://img.shields.io/badge/GTK4-libadwaita-4a86cf.svg)
![Python 3](https://img.shields.io/badge/python-3-yellow.svg)

**O Canivety é um aplicativo livre e de código aberto (GPL-3.0) para Linux que junta pequenas ferramentas do dia a
dia numa janela GTK4/libadwaita.** Cada ferramenta é um *módulo* que você liga ou desliga, no espírito do
[Microsoft PowerToys](https://github.com/microsoft/PowerToys): você só vê e roda o que usa. Sem dependências do
pip, sem serviço em segundo plano, sem conta.

[English](README.md)

## O que o Canivety faz?

| Módulo | O que faz | Precisa de |
|---|---|---|
| **Webcam do celular** (`webcam`) | Usa um celular Android como webcam USB no OBS Studio, em Linux, com um botão e sem Wi-Fi | `adb`, [IP Webcam](https://play.google.com/store/apps/details?id=com.pas.webcam) no celular |
| **Câmera virtual** (`camera_virtual`, avançado) | Faz a câmera do celular aparecer como webcam comum chamada "Canivety" no Meet, Zoom, Discord e navegadores (v4l2loopback + ffmpeg). Experimental | `ffmpeg`, `v4l2loopback`, módulo Webcam do celular rodando |
| **Bluetooth** (`bluetooth`) | Dá apelidos aos aparelhos Bluetooth pareados (fones, controles, caixas de som) e conecta ou desconecta | BlueZ |
| **Backup** (`backup`) | Exporta os ajustes do seu desktop (KDE Plasma ou GNOME: temas, atalhos, painéis, lista de apps Flatpak) para um `.tar.gz` e restaura em outro computador ou depois de formatar. Não mexe em senhas nem em dados de navegador | `flatpak` (opcional), `dconf` (GNOME) |
| **DNS** (`dns`, avançado) | Troca o servidor DNS de cada rede Wi-Fi ou cabo salva: Cloudflare, Google, Quad9 ou AdGuard (bloqueia anúncios e rastreadores). Um clique para voltar ao automático, ou um botão para mudar todas as redes de uma vez | NetworkManager (`nmcli`) |
| **Energia** (`energia`, avançado) | Escolhe o que acontece ao fechar a tampa do notebook e quando a tela apaga ou o computador suspende, na bateria e na tomada. Funciona no KDE Plasma e no GNOME | `kwriteconfig6` (KDE) ou `gsettings` (GNOME) |
| **Volume** (`volume`, avançado) | Libera o volume acima de 100% (até 150%) nas teclas e no painel, no GNOME e no KDE, e traz um controle para a saída atual | PipeWire (`wpctl`) |
| **Wolf** (`wolf`) | Abre um painel do serviço de streaming de jogos [Wolf](https://github.com/games-on-whales/wolf) e da GPU NVIDIA | `gjs`, Wolf, `nvidia-smi` |

Novos módulos são bem-vindos: um módulo é um arquivo Python (veja [Crie seu módulo](#crie-seu-módulo)).

## Em resumo

- **Tipo:** aplicativo de desktop e linha de comando, para Linux
- **Tecnologia:** Python 3, GTK4, libadwaita (sem pacotes Python extras)
- **Licença:** GPL-3.0
- **Configuração:** `~/.config/canivety/config.json` (módulos ligados, tamanho da janela e última página)
- **Padrão:** todos os módulos começam desligados; uma página **Início** recebe quem chega e cada módulo principal tem um botão **Usar**
- **Idiomas:** português (Brasil) e inglês, conforme o idioma do sistema
- **Testado em:** Nobara Linux 44 (base Fedora 44) com libadwaita 1.9 e GTK 4.22. Outras distribuições com GTK 4.12+
  e libadwaita 1.4+ (deduzido das APIs usadas) devem funcionar, mas não foram testadas.

## Instalar

Pelas [Releases](https://github.com/vinimvarjao/canivety/releases/latest) (cada versão traz os dois arquivos):
baixe `canivety.tar.gz`, extraia e rode `./install.sh`, ou instale o Flatpak (veja abaixo). Pelo código-fonte:

```bash
git clone https://github.com/vinimvarjao/canivety.git
cd canivety
./install.sh
```

O `install.sh` instala só para o seu usuário (sem `sudo`, prefixo padrão `~/.local`): copia o app, cria a entrada no
menu e o ícone do GNOME/KDE e o comando `canivety`. `PREFIX=/outra/pasta ./install.sh` muda o destino e
`./install.sh --desinstalar` remove tudo o que ele colocou. Se faltar GTK4/libadwaita para Python, ele mostra o comando
de instalação da sua distribuição. Para rodar sem instalar: `python3 canivety.py`.

**Flatpak (experimental).** Baixe `canivety.flatpak` na [última release](https://github.com/vinimvarjao/canivety/releases/latest/download/canivety.flatpak)
e rode `flatpak install --user canivety.flatpak`; ele não atualiza sozinho, então baixe de novo a cada versão. O manifesto
fica em [`flatpak/`](flatpak/local.moralzin.Canivety.yml). Dentro do sandbox os
módulos rodam os programas do sistema (`nmcli`, `gsettings`, `wpctl`, `adb`...) no host por `flatpak-spawn --host`, o
que exige a permissão `--talk-name=org.freedesktop.Flatpak` e na prática desfaz o sandbox. O módulo Wolf não aparece
no Flatpak. Não está no Flathub, e o Flathub pode recusar a permissão: o linter dele só libera
`org.freedesktop.Flatpak.*` para clientes Flatpak e apps de desenvolvimento, caso a caso (o nome exato usado aqui não foi checado).
No Nobara 44 (KDE Plasma, Wayland) foram testados o build com `flatpak-builder`, os comandos de terminal do Flatpak instalado
(`--teste`, `dns`, `energia`, `volume`, `bluetooth`, `backup`), a janela (todas as páginas renderizaram), o encerramento de um
processo do host iniciado de dentro do sandbox, a leitura e escrita no `dconf` e o caminho de erro do `flatpak install`.

Requisitos: Python 3, GTK4 e libadwaita com as ligações PyGObject (`python3-gobject`, `gtk4`, `libadwaita` no
Fedora). Cada módulo diz o que mais precisa; se faltar algo, a página do módulo avisa o que instalar em vez de falhar.

## Como usar o celular Android como webcam no Linux com o OBS?

O módulo **Webcam do celular** roda o app gratuito [IP Webcam](https://play.google.com/store/apps/details?id=com.pas.webcam)
e entrega o vídeo por um túnel USB (`adb forward`): sem atraso de Wi-Fi e sem drivers extras. O vídeo é MJPEG em
`http://127.0.0.1:8080/video` (medido 1920x1080 a 25 fps).

Uma vez no celular: instale o IP Webcam, dê a permissão de câmera, ponha **Audio mode: Disabled**, ligue a
**Depuração USB** e autorize o computador. Opcional, mas recomendado: ligue "Allow streaming in background"
(precisa da permissão "Sobrepor a outros apps") para a câmera seguir com a tela apagada; no celular do autor o consumo
líquido caiu de cerca de 233 mA para cerca de 25 mA.

Em toda vez:

1. Conecte o cabo e desbloqueie o celular com o PIN. O Canivety nunca digita nem contorna o PIN.
2. Ligue o módulo, abra **Webcam do celular** e clique em **Ligar câmera**. Ele cria o túnel, abre o IP Webcam,
   toca em *Start server*, confirma o aviso e fecha o anúncio sozinho (cerca de 30 s).
3. No OBS, adicione uma fonte de **Navegador** com a URL `http://127.0.0.1:8080/video`.
4. Use a chave **Câmera frontal** e o controle de **Zoom** (1x a 5x) na janela. Clique em **Desligar câmera** ao terminar.

| Sintoma | O que fazer |
|---|---|
| "Celular não encontrado" | Reconecte o cabo; a depuração USB precisa estar ligada. |
| Aviso para autorizar | Aceite "Permitir depuração USB" no celular. |
| Celular bloqueado | Digite o PIN; o módulo continua sozinho. |
| Imagem preta ou congelada no OBS | Atualize o cache da fonte de navegador; se continuar preta, use `http://127.0.0.1:8080/video?x=1` e troque o número a cada vez. |

Limites conhecidos: um celular por vez; o IP Webcam grátis mostra um anúncio a cada início de servidor, fechado pelo
botão "Close" em inglês, então o app precisa estar em inglês; sem o modo de segundo plano, a câmera congela quando a
tela apaga. Pelo terminal: `python3 canivety.py webcam status|ligar|desligar`.

## Como dar apelido a um aparelho Bluetooth no Linux?

Abra o módulo **Bluetooth**, edite o nome de um aparelho pareado e tecle Enter (ou o botão de aplicar). O botão de
seta devolve o nome original. O Canivety grava a propriedade `Alias` que o BlueZ guarda para cada aparelho, então
vale em todo programa que lê nomes Bluetooth (configurações do GNOME e do KDE, `bluetoothctl`, som do PipeWire). O
apelido fica só no seu computador; o aparelho continua se anunciando com o nome original para o resto do mundo.
Serve, por exemplo, para diferenciar dois fones ou dois controles iguais. Não precisa de root.

A mesma coisa pelo terminal:

```bash
python3 canivety.py bluetooth listar
python3 canivety.py bluetooth apelido AA:BB:CC:DD:EE:FF "Fone azul"   # nome vazio volta ao original
# equivalente sem o Canivety: `set-alias` no bluetoothctl, ou busctl:
busctl --system set-property org.bluez /org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF org.bluez.Device1 Alias s "Fone azul"
```

## O que o módulo Wolf faz?

O [Wolf](https://github.com/games-on-whales/wolf) transmite jogos e desktops de contêineres para clientes Moonlight.
O módulo **Wolf** mostra o estado do `wolf.service` e do helper privilegiado, e abre um painel (GJS, em janela
própria) com os controles do serviço, as sessões Moonlight ativas, carga, VRAM, temperatura e potência da GPU NVIDIA
e médias por jogo com dicas de ajuste. Lê a GPU pelo `nvidia-smi`, então serve só para NVIDIA. Instale o helper uma
vez com `sudo bash modulos/wolf/install-helper.sh` (a página do módulo mostra o comando pronto). O helper só roda
enquanto a janela está aberta e não expõe a API do Wolf por TCP. Detalhes em [modulos/wolf/README.md](modulos/wolf/README.md).

## Linha de comando

```bash
python3 canivety.py --help                         # lista os módulos
python3 canivety.py --versao                       # versão
python3 canivety.py --teste                        # autoteste de todos os módulos
python3 canivety.py webcam status --json           # estado da câmera do celular
python3 canivety.py bluetooth listar --json        # aparelhos pareados e apelidos
python3 canivety.py camera_virtual status          # estado da câmera virtual e da webcam do celular
python3 canivety.py wolf abrir                     # abre o painel do Wolf
python3 canivety.py backup criar                   # exporta os ajustes para ~/Backups/canivety-<data>.tar.gz
python3 canivety.py backup ver ARQUIVO.tar.gz      # mostra o que há no backup, sem mudar nada
python3 canivety.py backup restaurar ARQUIVO.tar.gz   # restaura (--sem-desktop / --sem-flatpak pulam partes)
python3 canivety.py dns listar                     # redes salvas e o provedor de DNS de cada uma
python3 canivety.py dns aplicar "Casa" adguard     # cloudflare | google | quad9 | adguard | auto (--simular: só mostra)
python3 canivety.py dns aplicar-todas cloudflare   # todas as redes salvas de uma vez
python3 canivety.py energia estado                 # tampa, tela e suspensão
python3 canivety.py energia definir tampa=nada tela=10 tomada=30   # minutos; --simular só mostra os comandos
python3 canivety.py volume definir 120             # volume da saída (0 a 150)
python3 canivety.py volume acima100 ligar          # libera acima de 100% nas teclas e no painel
```

**Backup e privacidade.** O arquivo guarda o dump do `dconf` do GNOME e arquivos de configuração do KDE, que podem
ter lista de apps e ids de aparelhos (por exemplo, um celular pareado). O Canivety o cria legível só por você
(`chmod 600`); confira antes de compartilhar. Só uma lista fixa de arquivos de ajustes é lida (nada de senhas,
chaveiro, dados de navegador ou `~/.ssh`); arquivos acima de 5 MB são ignorados. Restaurar sobrescreve os ajustes de
mesmo nome, depois de guardar uma cópia dos atuais.

**O que foi e o que não foi verificado.** Os autotestes, a ida e volta do DNS num perfil real do NetworkManager e uma
exportação do KDE restaurada numa pasta pessoal temporária rodaram no Nobara 44 (KDE Plasma, Wayland). Ainda não
testados: as chaves exatas do PowerDevil em todas as versões do Plasma (tiradas dos binários do Plasma 6, podem
variar), um teste físico de fechar a tampa, `dconf load` numa sessão GNOME, uma instalação nova de Flatpak a partir de um backup, a janela de senha do `pkexec` de dentro do
Flatpak e a regra da tampa via `pkexec` no GNOME.

## Acessibilidade e teclado

Feito para quem não é técnico e para quem usa o teclado ou um leitor de tela. Tudo abaixo está implementado; o
comportamento com leitor de tela (Orca) **ainda não foi testado**, então relatos são bem-vindos.

- Botões só com ícone têm nome acessível explícito, mudanças de estado são anunciadas pela API de acessibilidade do
  GTK e os problemas aparecem em linguagem simples, com o próximo passo, em vez de códigos de erro.
- Atalhos: `F1` janela de atalhos, `Ctrl+,` Módulos, `Ctrl+1` a `Ctrl+9` vão ao item da barra lateral, `Ctrl+Q` sai.
- O tamanho da janela e a última página são lembrados. Programas que faltam (`adb`, `gjs`, `ffmpeg`) vêm com o
  comando exato de instalação para Fedora/Nobara, Debian/Ubuntu, Arch ou openSUSE.

## Traduções

Os textos da interface usam gettext (os ids das mensagens são em português). O inglês fica em `po/en.po` e o
`locale/en/LC_MESSAGES/canivety.mo` compilado vai no repositório. Depois de mudar textos, rode `bash tools/i18n.sh`:
ele regera `po/canivety.pot`, atualiza e compila cada `po/<idioma>.po`. Para criar um idioma, copie
`po/canivety.pot` para `po/<idioma>.po`, traduza e rode o script.

## Crie seu módulo

Um módulo é um arquivo (ou pasta) em `modulos/` que define:

```python
NOME = "Minha ferramenta"          # aparece na barra lateral
DESCRICAO = "Uma linha sobre ela."
ICONE = "applications-utilities-symbolic"   # qualquer nome de ícone do seu tema
REQUISITOS = ["algum-programa"]    # programas necessários; sem eles a janela avisa
CATEGORIA = "geral"                # opcional: "geral" (padrão, aparece no Início) ou "avancado"
API = 1                            # opcional: módulo que exige API mais nova que a do app é ignorado

def pagina():                      # devolve um widget Adw (em geral Adw.PreferencesPage)
    ...

def cli(args): ...                 # opcional: `python3 canivety.py <módulo> ...`
def teste(): ...                   # opcional: roda com `--teste`
```

Importe o GTK dentro de `pagina()`, para os comandos de terminal nunca exigirem janela. Um módulo que falha ao
importar é ignorado e os outros seguem. Ajudantes compartilhados (tradução `_()`, dicas de instalação, rótulos
acessíveis, estados vazios) ficam em `comum.py`. Também dá para largar um módulo em
`~/.local/share/canivety/modulos/` sem mexer no app. Comece por `modulos/bluetooth.py`, o exemplo completo mais curto.

## Perguntas frequentes

**O Canivety é o mesmo que o Microsoft PowerToys?** Não. É um projeto independente para Linux, inspirado na ideia de
um app só com utilitários que se ligam e desligam. Não usa código do PowerToys e não tem relação com a Microsoft.

**Roda em Windows ou macOS?** Não, é só para Linux (usa GTK4, BlueZ por D-Bus e `adb`).

**Preciso ligar tudo?** Não. Todos os módulos começam desligados; só os ligados aparecem na barra lateral.

**O Canivety mexe nas configurações do celular ou do sistema?** O módulo do celular mantém a tela acesa enquanto o
cabo está ligado durante a abertura e restaura o seu valor original ao desligar a câmera. O módulo Bluetooth só grava o
apelido. O DNS só edita os campos de DNS da rede escolhida. A Energia grava os ajustes de energia do KDE/GNOME e, no GNOME, a regra da tampa é um arquivo pequeno em `/etc/systemd/logind.conf.d/` gravado via `pkexec` (removido por "Voltar tudo ao padrão"). Restaurar um backup sobrescreve os ajustes do desktop, então rode `backup ver` antes. Nada fica rodando em segundo plano depois de fechar a janela. A câmera virtual precisa de um
`pkexec modprobe v4l2loopback` (pedido pela janela, some ao reiniciar); fora isso, o Canivety não grava arquivos do sistema.

**Funciona no Wayland?** A janela é um app GTK4 comum e não usa ferramentas só de X11.

**Dá para usar a câmera do celular no Linux sem Wi-Fi?** Dá, é o que o módulo do celular faz, pelo USB.

## Licença

[GPL-3.0](LICENSE). O Wolf é um projeto separado, com licença MIT; o IP Webcam é um app de terceiros
e não faz parte deste repositório.
