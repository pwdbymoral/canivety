"""Módulo Câmera virtual: transforma o vídeo da Webcam do celular em /dev/videoN (v4l2loopback + ffmpeg)."""
import atexit
import os
import subprocess
import sys
import tempfile
import threading
import urllib.request

from comum import _, anunciar

NOME = "Câmera virtual"
DESCRICAO = "Faz a câmera do celular aparecer como webcam em Meet, Zoom, Discord e no navegador."
ICONE = "camera-video-symbolic"
REQUISITOS = ["ffmpeg"]
CATEGORIA = "avancado"

SYSFS = "/sys/class/video4linux"
MODULO = "/sys/module/v4l2loopback"
NOME_DISPOSITIVO = "Canivety"
COMANDO_ATIVAR = ["pkexec", "modprobe", "v4l2loopback", "devices=1", "video_nr=10",
                  "card_label=Canivety", "exclusive_caps=1"]

_proc = None  # ffmpeg ligado por este processo


def url_video():
    """A URL vem do módulo Webcam; se ele não puder ser importado, usa o padrão."""
    try:
        from modulos.webcam import URL_VIDEO
        return URL_VIDEO
    except Exception:
        return "http://127.0.0.1:8080/video"


def modulo_carregado():
    return os.path.isdir(MODULO)


def dispositivo_canivety(raiz=SYSFS):
    """Caminho /dev/videoN da câmera 'Canivety', ou None."""
    try:
        entradas = sorted(e for e in os.listdir(raiz) if e.startswith("video"))
    except OSError:
        return None
    for e in entradas:
        try:
            with open(os.path.join(raiz, e, "name"), encoding="utf-8") as f:
                if f.read().strip() == NOME_DISPOSITIVO:
                    return f"/dev/{e}"
        except OSError:
            pass
    return None


def argumentos(dispositivo, url):
    return ["ffmpeg", "-loglevel", "error", "-f", "mjpeg", "-i", url,
            "-vf", "format=yuv420p", "-f", "v4l2", dispositivo]


def servidor_responde():
    base = url_video().rsplit("/", 1)[0]
    try:
        urllib.request.urlopen(f"{base}/status.json?show_avail=0", timeout=2).close()
        return True
    except OSError:
        return False


def ligada():
    return _proc is not None and _proc.poll() is None


def ligar(dispositivo):
    global _proc
    _proc = subprocess.Popen(argumentos(dispositivo, url_video()), stdout=subprocess.DEVNULL,
                             stderr=subprocess.PIPE, text=True)
    return _proc


def desligar():
    global _proc
    p, _proc = _proc, None
    if p is None or p.poll() is not None:
        return
    p.terminate()
    try:
        p.wait(timeout=3)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()


def verificar():
    """Se o ffmpeg morreu, devolve o resumo do erro (uma vez)."""
    global _proc
    if _proc is None or _proc.poll() is None:
        return None
    linhas = _proc.stderr.read().strip().splitlines()
    _proc = None
    return "; ".join(linhas[-2:]) or _("sem detalhes")


atexit.register(desligar)  # não deixa o ffmpeg rodando sozinho ao fechar o Canivety


def pagina():
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk

    class Pagina(Adw.PreferencesPage):
        def __init__(self):
            super().__init__()
            prep = Adw.PreferencesGroup(title=_("Preparação"))
            self.linha_sistema = Adw.ActionRow(title=_("Câmera virtual no sistema"))
            self.estado_sistema = Gtk.Label(css_classes=["dim-label"])
            self.linha_sistema.add_suffix(self.estado_sistema)
            self.linha_celular = Adw.ActionRow(title=_("Webcam do celular ligada"))
            self.estado_celular = Gtk.Label(css_classes=["dim-label"])
            self.linha_celular.add_suffix(self.estado_celular)
            prep.add(self.linha_sistema)
            prep.add(self.linha_celular)
            self.add(prep)

            self.ativacao = Adw.PreferencesGroup(
                description=_("Isso é feito uma vez e some ao reiniciar o computador. Para carregar sozinho, "
                              "configure o sistema: o módulo em /etc/modules-load.d/ e as opções em "
                              "/etc/modprobe.d/. O Canivety não escreve esses arquivos."))
            self.botao_ativar = Gtk.Button(label=_("Ativar câmera virtual no sistema"), halign=Gtk.Align.CENTER,
                                           css_classes=["pill"])
            self.botao_ativar.connect("clicked", self.pedir_ativacao)
            self.ativacao.add(self.botao_ativar)
            self.add(self.ativacao)

            self.botao = Gtk.Button(halign=Gtk.Align.CENTER)
            self.botao.connect("clicked", self.alternar)
            self.status = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
            dica = Gtk.Label(label=_("Depois, escolha a câmera 'Canivety' no Meet, Zoom, Discord ou no navegador."),
                             wrap=True, css_classes=["dim-label"])
            caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=12, margin_bottom=12)
            for w in (self.botao, self.status, dica):
                caixa.append(w)
            controle = Adw.PreferencesGroup()
            controle.add(caixa)
            self.add(controle)

            self.connect("map", lambda w: self.atualizar())
            GLib.timeout_add_seconds(2, self.vigiar)

        def dizer(self, texto):
            self.status.set_label(texto)
            anunciar(self.status, texto)

        def atualizar(self):
            erro = verificar()
            if erro:
                self.dizer(_("A câmera virtual parou. Erro: {}").format(erro))
            dev = dispositivo_canivety()
            celular = servidor_responde()
            ligada_agora = ligada()
            self.estado_sistema.set_label(_("Pronto") if dev else _("Falta"))
            if dev:
                self.linha_sistema.set_subtitle("")
            elif modulo_carregado():
                self.linha_sistema.set_subtitle(_("O módulo está carregado, mas a câmera não apareceu."))
            else:
                self.linha_sistema.set_subtitle(_("O módulo ainda não está carregado."))
            self.ativacao.set_visible(dev is None)
            self.estado_celular.set_label(_("Pronto") if celular else _("Falta"))
            self.linha_celular.set_subtitle("" if celular else _("Ligue o módulo 'Webcam do celular' primeiro."))
            self.botao.set_label(_("Desligar câmera virtual") if ligada_agora else _("Ligar câmera virtual"))
            self.botao.set_css_classes(["pill", "destructive-action" if ligada_agora else "suggested-action"])

        def alternar(self, _botao):
            if ligada():
                desligar()
                self.dizer(_("Câmera virtual desligada."))
            elif dispositivo_canivety() is None:
                self.dizer(_("Ative a câmera virtual no sistema primeiro."))
            elif not servidor_responde():
                self.dizer(_("A Webcam do celular não está respondendo. Ligue o módulo 'Webcam do celular' primeiro."))
            else:
                try:
                    ligar(dispositivo_canivety())
                    self.dizer(_("Câmera virtual ligada. Escolha 'Canivety' no seu programa de vídeo."))
                except OSError as e:
                    self.dizer(_("Não consegui iniciar o ffmpeg: {}").format(e))
            self.atualizar()

        def pedir_ativacao(self, _botao):
            self.dizer(_("Pedindo sua autorização para ativar a câmera virtual..."))
            threading.Thread(target=self.ativar_em_segundo_plano, daemon=True).start()

        def ativar_em_segundo_plano(self):
            """Roda fora da janela: o pkexec pode esperar a senha."""
            try:
                rc = subprocess.run(COMANDO_ATIVAR, capture_output=True, timeout=120).returncode
            except (OSError, subprocess.TimeoutExpired):
                rc = -1
            GLib.idle_add(self.fim_ativacao, rc)

        def fim_ativacao(self, rc):
            if rc == 0 and dispositivo_canivety():
                msg = _("Câmera virtual ativada. Ela some ao reiniciar o computador.")
            elif rc == 0:
                msg = _("O módulo carregou, mas a câmera Canivety não apareceu. Tente de novo ou reinicie.")
            elif rc in (126, 127):
                msg = _("A autorização não foi concedida. A câmera virtual continua desativada.")
            elif rc < 0:
                msg = _("Não consegui pedir a autorização ou a espera demorou demais.")
            else:
                msg = _("O módulo v4l2loopback não está instalado. Instale-o pelo gerenciador de pacotes da sua "
                        "distribuição (ex.: no Fedora/Nobara: pacote akmod-v4l2loopback; no Debian/Ubuntu: "
                        "v4l2loopback-dkms).")
            self.dizer(msg)
            self.atualizar()
            return False

        def vigiar(self):
            """Timer: só olha o ffmpeg com a página visível. Devolve True para continuar."""
            if self.get_mapped() and _proc is not None and _proc.poll() is not None:
                self.atualizar()
            return True

    return Pagina()


def _ajuda():
    return _("uso: canivety camera_virtual status | ligar | desligar | --help\n"
             "  status    mostra se a câmera 'Canivety' e a Webcam do celular estão prontas\n"
             "  ligar     liga a câmera virtual neste terminal (Ctrl+C desliga)\n"
             "  desligar  só funciona no terminal onde ela foi ligada, ou pelo botão da janela")


def cli(args):
    if args == ["--help"]:
        print(_ajuda())
        return
    if args == ["status"]:
        dev = dispositivo_canivety()
        celular = servidor_responde()
        print(_("Câmera virtual: {}").format(dev or _("não encontrada")))
        print(_("Webcam do celular: {}").format(_("respondendo") if celular else _("não responde")))
        sys.exit(0 if dev and celular else 1)
    if args in (["ligar"], ["on"]):
        dev = dispositivo_canivety()
        if dev is None:
            sys.exit(_("Câmera virtual não encontrada. Ative-a pela janela do Canivety antes."))
        if not servidor_responde():
            sys.exit(_("A Webcam do celular não está respondendo. Ligue o módulo 'Webcam do celular' primeiro."))
        try:
            p = ligar(dev)
        except OSError as e:
            sys.exit(_("Não consegui iniciar o ffmpeg: {}").format(e))
        print(_("Câmera virtual ligada em {}. Ctrl+C desliga.").format(dev), flush=True)
        try:
            rc = p.wait()
        except KeyboardInterrupt:
            desligar()
            print(_("Câmera virtual desligada."))
            return
        if rc:
            sys.exit(_("O ffmpeg parou: {}").format(verificar()))
        return
    if args in (["desligar"], ["off"]):
        sys.exit(_("Não dá para desligar daqui. Use Ctrl+C no terminal onde ligou, ou o botão na janela do Canivety."))
    print(_ajuda(), file=sys.stderr)
    sys.exit(2)


def teste():
    with tempfile.TemporaryDirectory() as r:
        for pasta, nome in [("video0", "Câmera integrada"), ("video1", "Canivety")]:
            os.makedirs(os.path.join(r, pasta))
            with open(os.path.join(r, pasta, "name"), "w", encoding="utf-8") as f:
                f.write(nome + "\n")
        assert dispositivo_canivety(r) == "/dev/video1"
        assert dispositivo_canivety(os.path.join(r, "nao_existe")) is None
    with tempfile.TemporaryDirectory() as r:
        os.makedirs(os.path.join(r, "video0"))
        with open(os.path.join(r, "video0", "name"), "w", encoding="utf-8") as f:
            f.write("Outra câmera\n")
        assert dispositivo_canivety(r) is None
    assert argumentos("/dev/video10", "http://127.0.0.1:8080/video") == [
        "ffmpeg", "-loglevel", "error", "-f", "mjpeg", "-i", "http://127.0.0.1:8080/video",
        "-vf", "format=yuv420p", "-f", "v4l2", "/dev/video10"]
    assert url_video().endswith("/video")
