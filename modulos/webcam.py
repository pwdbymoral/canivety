"""Módulo Webcam do celular: liga e desliga o IP Webcam pelo cabo USB (adb forward) e mostra o estado."""
import json
import os
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.request

NOME = "Webcam do celular"
DESCRICAO = "Usa a câmera do celular Android (IP Webcam) como webcam no OBS, pelo cabo USB."
ICONE = "camera-web-symbolic"
REQUISITOS = ["adb"]

PORTA = 8080
URL_VIDEO = f"http://127.0.0.1:{PORTA}/video"
APP = "com.pas.webcam"
GUARDA = os.path.expanduser("~/.cache/webcam-celular/stay_on")  # valor original de stay_on_while_plugged_in


class Erro(Exception):
    pass


def adb(*args, timeout=10):
    try:
        return subprocess.run(["adb", *args], capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def http(caminho, timeout=1.5):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORTA}{caminho}", timeout=timeout) as r:
            return r.read()
    except (OSError, ValueError):
        return None


# --- leitores de texto (cobertos pelo --teste) ---

def ler_aparelho(saida):
    """Primeiro aparelho de `adb devices -l` -> (estado, modelo) ou (None, None)."""
    for linha in saida.splitlines()[1:]:
        p = linha.split()
        if len(p) >= 2:
            m = re.search(r"model:(\S+)", linha)
            return p[1], m.group(1) if m else p[0]
    return None, None


def ler_bateria(saida):
    nivel = re.search(r"level: (\d+)", saida)
    if not nivel:
        return "—"
    carregando = re.search(r"(AC|USB|Wireless) powered: true", saida)
    return f"{nivel.group(1)}%" + (" · carregando" if carregando else "")


def ler_tela(saida):
    if "isKeyguardShowing=true" in saida:
        return "bloqueada"
    return "apagada" if "mWakefulness=Asleep" in saida else "acesa"


def jpeg_tamanho(dados):
    """(largura, altura) lendo o cabeçalho SOF do JPEG, ou None."""
    i = 2
    while i + 9 < len(dados) and dados[i] == 0xFF:
        if dados[i + 1] in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", dados[i + 5:i + 9])
            return w, h
        i += 2 + struct.unpack(">H", dados[i + 2:i + 4])[0]
    return None


# --- estado ---

_resolucao = None  # shortcut: lida uma vez por sessão do servidor, para não inflar o contador de conexões do app


def estado():
    global _resolucao
    est, modelo = ler_aparelho(adb("devices", "-l"))
    e = {"aparelho": est, "modelo": modelo, "servidor": False}
    if est == "device":
        info = adb("shell", "dumpsys battery; dumpsys power | grep mWakefulness=; dumpsys window | grep isKeyguardShowing")
        e["bateria"], e["tela"] = ler_bateria(info), ler_tela(info)
    e["tunel"] = f"tcp:{PORTA} tcp:{PORTA}" in adb("forward", "--list")
    bruto = http("/status.json?show_avail=0") if e["tunel"] else None
    if bruto:
        try:
            s = json.loads(bruto)
            e["servidor"] = True
            e["conexoes"] = s.get("video_connections", 0)
            e["qualidade"] = s.get("curvals", {}).get("quality", "?")
            e["frontal"] = s.get("curvals", {}).get("ffc") == "on"
            e["zoom"] = int(s.get("curvals", {}).get("zoom", 100)) / 100
        except ValueError:
            pass
    if e["servidor"]:
        if _resolucao is None:
            quadro = http("/shot.jpg", timeout=3)
            _resolucao = jpeg_tamanho(quadro) if quadro else None
        e["resolucao"] = _resolucao
    else:
        _resolucao = None
    return e


# --- ações ---

def acordar():
    """Acende a tela e tenta tirar o bloqueio de deslizar. False se ficou bloqueado (PIN: só o usuário destrava)."""
    verifica = "dumpsys power | grep mWakefulness=; dumpsys window | grep isKeyguardShowing"
    s = adb("shell", verifica)
    if "mWakefulness=Asleep" in s:
        adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
        time.sleep(1)
    if "isKeyguardShowing=true" in s or "mWakefulness=Asleep" in s:
        adb("shell", "wm", "dismiss-keyguard")
        time.sleep(1)
        if "isKeyguardShowing=true" in adb("shell", verifica):
            adb("shell", "input", "swipe", "540", "2000", "540", "500", "200")
            time.sleep(1)
    return "isKeyguardShowing=true" not in adb("shell", verifica)


def manter_acordado(sim):
    """Com USB ligado a tela não apaga, então não bloqueia. Guarda o valor original para restaurar."""
    if sim and not os.path.exists(GUARDA):
        atual = adb("shell", "settings", "get", "global", "stay_on_while_plugged_in").strip()
        atual = atual if atual.isdigit() else "0"
        os.makedirs(os.path.dirname(GUARDA), exist_ok=True)
        open(GUARDA, "w").write(atual)
        adb("shell", "settings", "put", "global", "stay_on_while_plugged_in", str(int(atual) | 2))
    elif not sim and os.path.exists(GUARDA):
        adb("shell", "settings", "put", "global", "stay_on_while_plugged_in", open(GUARDA).read().strip())
        os.remove(GUARDA)


def tocar(xml, rotulo):
    """Toca no centro do elemento com esse texto ou content-desc. True se achou."""
    for no in re.findall(r"<node [^>]*>", xml):
        if f'text="{rotulo}"' in no or f'content-desc="{rotulo}"' in no:
            x0, y0, x1, y1 = map(int, re.search(r"bounds=\"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", no).groups())
            adb("shell", "input", "tap", str((x0 + x1) // 2), str((y0 + y1) // 2))
            return True
    return False


def ligar(msg):
    est, _ = ler_aparelho(adb("devices", "-l"))
    if est is None:
        raise Erro("Celular não encontrado. Conecte o cabo USB.")
    if est != "device":
        raise Erro("Aceite o aviso de depuração USB na tela do celular.")
    msg("Criando o túnel USB…")
    adb("forward", f"tcp:{PORTA}", f"tcp:{PORTA}")
    manter_acordado(True)
    if http("/status.json?show_avail=0"):
        return
    msg("Abrindo o IP Webcam…")
    limite = time.time() + 120  # inclui o tempo de o usuário desbloquear
    while not acordar():
        if time.time() > limite:
            raise Erro("O celular continua bloqueado. Desbloqueie com seu PIN e tente de novo.")
        msg("Celular bloqueado: desbloqueie com seu PIN. Aguardando…")
        time.sleep(3)
    adb("shell", "am", "force-stop", APP)  # um app travado pela tela apagada não se recupera sozinho
    adb("shell", "monkey", "-p", APP, "-c", "android.intent.category.LAUNCHER", "1")
    time.sleep(3)
    limite = time.time() + 90
    while time.time() < limite:
        if http("/status.json?show_avail=0"):
            # Com "Allow streaming in background" a câmera segue com a tela apagada e gasta menos bateria.
            adb("shell", "input", "keyevent", "KEYCODE_SLEEP")
            return
        if not acordar():
            msg("Celular bloqueado: desbloqueie com seu PIN. Aguardando…")
            time.sleep(3)
            continue
        xml = adb("exec-out", "uiautomator", "dump", "/dev/tty")
        if f'package="{APP}"' not in xml:  # só toca com o IP Webcam na frente
            time.sleep(3)
            continue
        if tocar(xml, "Close"):
            msg("Fechando o anúncio…")
        elif "short advertisement" in xml and tocar(xml, "OK"):
            msg("Confirmando o aviso de anúncio…")
        elif tocar(xml, "Start server"):
            msg("Iniciando o servidor…")
        elif "IP Webcam settings" in xml:
            adb("shell", "input", "swipe", "540", "1900", "540", "500", "300")
        time.sleep(3)
    raise Erro("Não consegui iniciar o servidor. Olhe a tela do celular.")


def camera_frontal(sim):
    """Troca a câmera com o servidor no ar. Devolve False se o app não respondeu."""
    global _resolucao
    _resolucao = None
    return http(f"/settings/ffc?set={'on' if sim else 'off'}", timeout=6) is not None


def valor_zoom(x):
    """O app só aceita 100, 109, 118… (passos de 9): leva o zoom ao valor aceito mais próximo."""
    return 100 + 9 * round((x * 100 - 100) / 9)


def zoom(x):
    """Zoom da câmera com o servidor no ar. Devolve False se o app não respondeu."""
    return http(f"/settings/zoom?set={valor_zoom(x)}", timeout=6) is not None


def desligar(msg):
    msg("Parando o servidor…")
    adb("shell", "am", "force-stop", APP)
    manter_acordado(False)
    adb("forward", "--remove", f"tcp:{PORTA}")


# --- janela ---

def pagina():
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk

    class Pagina(Adw.PreferencesPage):
        def __init__(self):
            super().__init__()
            self.ocupado = self.lendo = self.no_ar = self.sincronizando = False
            pagina = self
            grupo = Adw.PreferencesGroup(title="Estado")
            self.linhas = {}
            for chave, titulo in [("aparelho", "Celular"), ("bateria", "Bateria do celular"), ("tunel", "Túnel USB"),
                                  ("servidor", "Servidor IP Webcam"), ("video", "Vídeo")]:
                self.linhas[chave] = Adw.ActionRow(title=titulo, subtitle="…")
                grupo.add(self.linhas[chave])
            pagina.add(grupo)
            g_url = Adw.PreferencesGroup(title="Para o OBS", description="Fonte de Navegador, com esta URL:")
            url = Adw.ActionRow(title=URL_VIDEO, title_selectable=True)
            copiar = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Copiar")
            copiar.add_css_class("flat")
            copiar.connect("clicked", lambda _: self.get_clipboard().set(URL_VIDEO))
            url.add_suffix(copiar)
            g_url.add(url)
            pagina.add(g_url)
            g_cam = Adw.PreferencesGroup()
            self.frontal = Adw.SwitchRow(title="Câmera frontal", subtitle="Desligado: câmera traseira", sensitive=False)
            self.frontal.connect("notify::active", self.trocar_camera)
            g_cam.add(self.frontal)
            self.zoom = Adw.ActionRow(title="Zoom", subtitle="1x a 5x. Volta a 1x ao reiniciar o servidor", sensitive=False)
            self.escala = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 5, 0.1)
            self.escala.set_size_request(220, -1)
            self.escala.set_valign(Gtk.Align.CENTER)
            self.escala.set_draw_value(True)
            self.escala.set_format_value_func(lambda _s, v: f"{v:.1f}x")
            self.escala.connect("value-changed", self.trocar_zoom)
            self.zoom.add_suffix(self.escala)
            g_cam.add(self.zoom)
            self.zoom_pendente, self.zoom_ate = None, 0
            pagina.add(g_cam)
            g_acao = Adw.PreferencesGroup()
            self.botao = Gtk.Button(label="Verificando…", sensitive=False)
            self.botao.add_css_class("pill")
            self.botao.connect("clicked", self.clicar)
            self.spinner = Gtk.Spinner()
            self.aviso = Gtk.Label(wrap=True, margin_top=8)
            caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            for w in (self.botao, self.spinner, self.aviso):
                caixa.append(w)
            g_acao.add(caixa)
            pagina.add(g_acao)
            self.connect("map", lambda _: self.atualizar())
            GLib.timeout_add_seconds(3, self.atualizar)

        def atualizar(self):
            # só consulta o celular enquanto a página está visível
            if self.get_mapped() and not (self.ocupado or self.lendo):
                self.lendo = True
                threading.Thread(target=lambda: GLib.idle_add(self.mostrar, estado()), daemon=True).start()
            return True

        def mostrar(self, e):
            self.lendo = False
            l = self.linhas
            texto = {None: "Não encontrado: conecte o cabo", "device": f"{e['modelo']} · conectado"}
            l["aparelho"].set_subtitle(texto.get(e["aparelho"], "Aguardando autorização no celular")
                                      + (f" · tela {e['tela']}" if "tela" in e else ""))
            l["bateria"].set_subtitle(e.get("bateria", "—"))
            l["tunel"].set_subtitle(f"Ativo na porta {PORTA}" if e["tunel"] else "Inativo")
            l["servidor"].set_subtitle("No ar" if e["servidor"] else "Parado")
            if e["servidor"]:
                r = e.get("resolucao")
                n = e["conexoes"]
                l["video"].set_subtitle(f"{f'{r[0]}x{r[1]}' if r else '?'} · qualidade {e['qualidade']} · "
                                        f"{n} conexão(ões) de vídeo")
            else:
                l["video"].set_subtitle("—")
            self.no_ar = e["servidor"]
            self.frontal.set_sensitive(self.no_ar and not self.ocupado)
            self.frontal.set_subtitle("Ligado: câmera frontal" if e.get("frontal") else "Desligado: câmera traseira")
            if e.get("frontal", False) != self.frontal.get_active():
                self.sincronizando = True  # muda a chave sem disparar a troca
                self.frontal.set_active(e.get("frontal", False))
                self.sincronizando = False
            self.zoom.set_sensitive(self.no_ar and not self.ocupado)
            # logo depois de mexer no controle o celular ainda devolve o valor antigo: não sobrescreve
            if self.zoom_pendente is None and time.time() > self.zoom_ate and abs(e.get("zoom", 1) - self.escala.get_value()) > 0.05:
                self.sincronizando = True
                self.escala.set_value(e.get("zoom", 1))
                self.sincronizando = False
            if not self.ocupado:
                self.botao.set_label("Desligar câmera" if self.no_ar else "Ligar câmera")
                for c, a in (("destructive-action", self.no_ar), ("suggested-action", not self.no_ar)):
                    (self.botao.add_css_class if a else self.botao.remove_css_class)(c)
                self.botao.set_sensitive(self.no_ar or e["aparelho"] == "device")

        def trocar_camera(self, chave, _):
            if self.sincronizando:
                return
            sim = chave.get_active()
            chave.set_sensitive(False)

            def trabalho():
                ok = camera_frontal(sim)
                GLib.idle_add(self.aviso.set_label, "" if ok else "O app não respondeu à troca de câmera.")
                GLib.idle_add(self.atualizar)
            threading.Thread(target=trabalho, daemon=True).start()

        def trocar_zoom(self, escala):
            if self.sincronizando:
                return
            if self.zoom_pendente is not None:
                GLib.source_remove(self.zoom_pendente)
            # espera o usuário parar de arrastar antes de falar com o celular
            self.zoom_pendente = GLib.timeout_add(250, self.enviar_zoom, escala.get_value())

        def enviar_zoom(self, x):
            self.zoom_pendente = None
            self.zoom_ate = time.time() + 4
            threading.Thread(target=lambda: GLib.idle_add(
                self.aviso.set_label, "" if zoom(x) else "O app não respondeu ao zoom."), daemon=True).start()
            return False

        def clicar(self, _):
            ligando = not self.no_ar
            self.ocupado = True
            self.botao.set_sensitive(False)
            self.spinner.start()

            def trabalho():
                try:
                    (ligar if ligando else desligar)(lambda m: GLib.idle_add(self.aviso.set_label, m))
                    fim = ("Câmera ligada. Se a imagem no OBS estiver preta, atualize a fonte de navegador."
                           if ligando else "Câmera desligada.")
                except Erro as ex:
                    fim = str(ex)
                GLib.idle_add(self.terminou, fim)
            threading.Thread(target=trabalho, daemon=True).start()

        def terminou(self, fim):
            self.ocupado = False
            self.spinner.stop()
            self.aviso.set_label(fim)
            self.atualizar()

    return Pagina()


def teste():
    assert ler_aparelho("List of devices attached\nabc12345\tdevice usb:1-3 model:M2102J20SG device:vayu\n") == ("device", "M2102J20SG")
    assert ler_aparelho("List of devices attached\n\n") == (None, None)
    assert ler_aparelho("List of devices attached\nabc\tunauthorized\n") == ("unauthorized", "abc")
    assert ler_bateria("  USB powered: true\n  level: 48\n") == "48% · carregando"
    assert ler_bateria("  AC powered: false\n  USB powered: false\n  level: 80\n") == "80%"
    assert ler_tela("isKeyguardShowing=true\nmWakefulness=Awake") == "bloqueada"
    assert ler_tela("mWakefulness=Asleep") == "apagada" and ler_tela("mWakefulness=Awake isKeyguardShowing=false") == "acesa"
    assert valor_zoom(1) == 100 and valor_zoom(2) == 199 and valor_zoom(5) == 496
    sof = b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x11\x08\x04\x38\x07\x80" + b"\x00" * 10
    assert jpeg_tamanho(sof) == (1920, 1080)
    assert jpeg_tamanho(b"nao e jpeg") is None
    print("ok")


def cli(args):
    cmd = args[0] if args else ""
    if cmd == "status":
        print(json.dumps(estado(), ensure_ascii=False, indent=1))
    elif cmd in ("ligar", "desligar"):
        try:
            {"ligar": ligar, "desligar": desligar}[cmd](print)
            print("ok")
        except Erro as ex:
            sys.exit(str(ex))
    else:
        sys.exit("uso: canivety webcam status|ligar|desligar")
