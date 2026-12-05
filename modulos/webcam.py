"""Módulo Webcam do celular: liga e desliga o IP Webcam pelo cabo USB (adb forward) e mostra o estado."""
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

from comum import _, anunciar, como_instalar, rodar, rotular

NOME = _("Webcam do celular")
DESCRICAO = _("Usa a câmera do celular Android (IP Webcam) como webcam no OBS, pelo cabo USB.")
ICONE = "camera-web-symbolic"
REQUISITOS = ["adb"]

PORTA = 8080
URL_VIDEO = f"http://127.0.0.1:{PORTA}/video"
APP = "com.pas.webcam"
GUARDA = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "canivety", "webcam_stay_on")  # valor original de stay_on_while_plugged_in
GUARDA_ROTACAO = os.path.join(os.path.dirname(GUARDA), "webcam_auto_rotate")  # valor original de accelerometer_rotation
GUARDA_ANTIGA = os.path.expanduser("~/.cache/webcam-celular/stay_on")  # local da versão anterior do módulo
PASSOS = [_("criando o túnel USB"), _("abrindo o IP Webcam"), _("iniciando o servidor")]

_serial = None  # aparelho escolhido por selecionar(); vai como -s em todos os comandos adb
_falha = None   # última falha do próprio adb: "ausente" (não instalado) | "travado" (não respondeu) | None


class Erro(Exception):
    pass


def adb(*args, timeout=10):
    global _falha
    _falha = None
    cmd = ["adb"]
    if _serial and args[0] not in ("devices", "kill-server", "start-server"):
        cmd += ["-s", _serial]
    try:
        r = rodar(cmd + list(args), capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        _falha = "ausente"
        return ""
    except (OSError, subprocess.TimeoutExpired):
        _falha = "travado"
        return ""
    if "cannot connect to daemon" in r.stderr:  # o servidor do adb não respondeu (o aviso "daemon started" é normal)
        _falha = "travado"
    return r.stdout


def selecionar():
    """Escolhe o aparelho (o primeiro 'device', senão o primeiro da lista) e o usa nos próximos comandos adb."""
    global _serial
    a = escolher(adb("devices", "-l"))
    _serial = a[0] if a else None
    return a


def pronto():
    a = selecionar()
    return a is not None and a[1] == "device"


def http(caminho, timeout=1.5):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORTA}{caminho}", timeout=timeout) as r:
            return r.read()
    except (OSError, ValueError):
        return None


def msg_adb(falha):
    """Texto para uma falha do próprio adb (não instalado ou sem resposta), ou None."""
    if falha == "ausente":
        return _("O adb não está instalado. Instale com: {c}").format(c=como_instalar("adb") or "android-tools")
    if falha == "travado":
        return _("O adb não respondeu. Reinicie com 'adb kill-server' e tente de novo.")
    return None


# --- leitores de texto (cobertos pelo --teste) ---

def ler_aparelhos(saida):
    """[(serial, estado, modelo)] de `adb devices -l`."""
    lista = []
    for linha in saida.splitlines()[1:]:
        p = linha.split()
        if len(p) >= 2:
            m = re.search(r"model:(\S+)", linha)
            lista.append((p[0], p[1], m.group(1) if m else p[0]))
    return lista


def escolher(saida):
    """Aparelho a usar: o primeiro 'device' (pronto), senão o primeiro da lista. (serial, estado, modelo) ou None."""
    lista = ler_aparelhos(saida)
    pron = [a for a in lista if a[1] == "device"]
    return (pron or lista or [None])[0]


def ler_aparelho(saida):
    """Aparelho escolhido -> (estado, modelo) ou (None, None)."""
    a = escolher(saida)
    return (a[1], a[2]) if a else (None, None)


def ler_app(saida):
    return f"package:{APP}" in saida


def ler_bateria(saida):
    nivel = re.search(r"level: (\d+)", saida)
    if not nivel:
        return "—"
    carregando = re.search(r"(AC|USB|Wireless) powered: true", saida)
    return f"{nivel.group(1)}%" + (_(" · carregando") if carregando else "")


def ler_tela(saida):
    if "isKeyguardShowing=true" in saida:
        return _("bloqueada")
    return _("apagada") if "mWakefulness=Asleep" in saida else _("acesa")


def coordenadas_swipe(saida, inicio, fim):
    """x1 y1 x2 y2 de um deslize vertical no centro, a partir de `adb shell wm size`. None se não der para ler."""
    m = re.search(r"Physical size: (\d+)x(\d+)", saida)
    if not m:
        return None
    w, h = int(m[1]), int(m[2])
    return str(w // 2), str(round(h * inicio)), str(w // 2), str(round(h * fim))


def swipe(inicio, fim, padrao):
    return coordenadas_swipe(adb("shell", "wm", "size"), inicio, fim) or padrao


def checklist(aparelho, tem_app, falha=None):
    """Preparação: {chave: (ok, dica)}; ok é True, False ou None (ainda não dá para ver)."""
    ligado = aparelho is not None
    autorizado = ligado and aparelho[1] == "device"
    return {
        "cabo": (ligado, "" if ligado else (msg_adb(falha) or _("Conecte o cabo USB do celular ao computador."))),
        "depuracao": (autorizado if ligado else None,
                      _("Aceite o aviso 'Permitir depuração USB' na tela do celular.")),
        "app": (tem_app if autorizado else None, _("Instale o app IP Webcam pelo botão ao lado.")),
    }


def texto_zoom(v):
    """Valor falado do zoom: 2.0 -> '2,0 vezes'."""
    return _("{n} vezes").format(n=f"{v:.1f}".replace(".", _(",")))  # _(",") = separador decimal


def migrar_guarda(antiga=None, nova=None):
    """Move o arquivo de guarda da versão anterior para o caminho novo, se só o antigo existir."""
    antiga, nova = antiga or GUARDA_ANTIGA, nova or GUARDA
    if os.path.exists(antiga) and not os.path.exists(nova):
        os.makedirs(os.path.dirname(nova), exist_ok=True)
        os.replace(antiga, nova)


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
    a = selecionar()
    est, modelo = (a[1], a[2]) if a else (None, None)
    e = {"aparelho": est, "modelo": modelo, "servidor": False, "falha_adb": _falha}
    info = ""
    if est == "device":
        info = adb("shell", "dumpsys battery; dumpsys power | grep mWakefulness=; dumpsys window | grep isKeyguardShowing; "
                            f"pm list packages {APP}")
        e["bateria"], e["tela"] = ler_bateria(info), ler_tela(info)
    e["checklist"] = checklist(a, ler_app(info) if est == "device" else None, e["falha_adb"])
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

def conferir(cancelar):
    if cancelar.is_set():
        raise Erro(_("Cancelado"))


def pausa(cancelar, segundos):
    """Espera, mas acorda na hora se o usuário cancelar."""
    if cancelar.wait(segundos):
        raise Erro(_("Cancelado"))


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
            adb("shell", "input", "swipe", *swipe(0.83, 0.21, ("540", "2000", "540", "500")), "200")
            time.sleep(1)
    return "isKeyguardShowing=true" not in adb("shell", verifica)


def manter_acordado(sim):
    """Com USB ligado a tela não apaga, então não bloqueia. Guarda o valor original para restaurar."""
    migrar_guarda()
    if sim and not os.path.exists(GUARDA):
        atual = adb("shell", "settings", "get", "global", "stay_on_while_plugged_in").strip()
        atual = atual if atual.isdigit() else "0"
        os.makedirs(os.path.dirname(GUARDA), exist_ok=True)
        with open(GUARDA, "w") as f:
            f.write(atual)
        adb("shell", "settings", "put", "global", "stay_on_while_plugged_in", str(int(atual) | 2))
    elif not sim and os.path.exists(GUARDA) and pronto():  # sem celular, a guarda fica para tentar depois
        with open(GUARDA) as f:
            original = f.read().strip()
        adb("shell", "settings", "put", "global", "stay_on_while_plugged_in", original)
        os.remove(GUARDA)


def travar_retrato(sim):
    """O IP Webcam gira com o sensor mesmo com a rotação bloqueada (e a tela fica em paisagem, fora do que os toques esperam).
    Travar com o app aberto o põe em retrato. Guarda a rotação automática original para restaurar."""
    if sim:
        if not os.path.exists(GUARDA_ROTACAO):
            atual = adb("shell", "settings", "get", "system", "accelerometer_rotation").strip()
            os.makedirs(os.path.dirname(GUARDA_ROTACAO), exist_ok=True)
            with open(GUARDA_ROTACAO, "w") as f:
                f.write(atual if atual.isdigit() else "0")
        adb("shell", "wm", "user-rotation", "lock", "0")
    elif os.path.exists(GUARDA_ROTACAO) and pronto():  # sem celular, a guarda fica para tentar depois
        with open(GUARDA_ROTACAO) as f:
            original = f.read().strip()
        if original == "1":
            adb("shell", "wm", "user-rotation", "free")
        os.remove(GUARDA_ROTACAO)


def tocar(xml, rotulo):
    """Toca no centro do elemento com esse texto ou content-desc. True se achou."""
    for no in re.findall(r"<node [^>]*>", xml):
        if f'text="{rotulo}"' in no or f'content-desc="{rotulo}"' in no:
            x0, y0, x1, y1 = map(int, re.search(r"bounds=\"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", no).groups())
            adb("shell", "input", "tap", str((x0 + x1) // 2), str((y0 + y1) // 2))
            return True
    return False


def passo(msg, n):
    msg(_("Passo {n} de {t}: {o}…").format(n=n, t=len(PASSOS), o=PASSOS[n - 1]))


def ligar(msg, cancelar):
    """Liga a câmera. `msg(texto)` mostra o progresso; `cancelar` (threading.Event) para e desfaz o que fez."""
    a = selecionar()
    if a is None:
        raise Erro(msg_adb(_falha) or _("Celular não encontrado. Conecte o cabo USB e tente de novo."))
    if a[1] != "device":
        raise Erro(_("Aceite o aviso 'Permitir depuração USB' na tela do celular e tente de novo."))
    try:
        _subir(msg, cancelar)
    except Erro:
        if cancelar.is_set():
            limpar()
        raise


def _subir(msg, cancelar):
    conferir(cancelar)
    passo(msg, 1)
    adb("forward", f"tcp:{PORTA}", f"tcp:{PORTA}")
    manter_acordado(True)
    if http("/status.json?show_avail=0"):
        return
    passo(msg, 2)
    limite = time.time() + 120  # inclui o tempo de o usuário desbloquear
    while not acordar():
        conferir(cancelar)
        if time.time() > limite:
            raise Erro(_("O celular continua bloqueado. Desbloqueie com seu PIN e tente de novo."))
        msg(_("Celular bloqueado: desbloqueie com seu PIN. Aguardando…"))
        pausa(cancelar, 3)
    adb("shell", "am", "force-stop", APP)  # um app travado pela tela apagada não se recupera sozinho
    adb("shell", "monkey", "-p", APP, "-c", "android.intent.category.LAUNCHER", "1")
    pausa(cancelar, 3)
    passo(msg, 3)
    limite = time.time() + 90
    while time.time() < limite:
        conferir(cancelar)
        if http("/status.json?show_avail=0"):
            # Com "Allow streaming in background" a câmera segue com a tela apagada e gasta menos bateria.
            adb("shell", "input", "keyevent", "KEYCODE_SLEEP")
            return
        if not acordar():
            msg(_("Celular bloqueado: desbloqueie com seu PIN. Aguardando…"))
            pausa(cancelar, 3)
            continue
        xml = adb("exec-out", "uiautomator", "dump", "/dev/tty")
        if f'package="{APP}"' not in xml:  # só toca com o IP Webcam na frente
            pausa(cancelar, 3)
            continue
        if "rotation=\"0\"" not in xml:  # girou (ou ainda não foi travado): trava e lê a tela de novo em retrato
            travar_retrato(True)
            pausa(cancelar, 1)
            xml = adb("exec-out", "uiautomator", "dump", "/dev/tty")
        if tocar(xml, "Close"):
            msg(_("Fechando o anúncio…"))
        elif "short advertisement" in xml and tocar(xml, "OK"):
            msg(_("Confirmando o aviso de anúncio…"))
        elif tocar(xml, "Start server"):
            msg(_("Iniciando o servidor…"))
        elif "IP Webcam settings" in xml:
            adb("shell", "input", "swipe", *swipe(0.79, 0.21, ("540", "1900", "540", "500")), "300")
        pausa(cancelar, 3)
    raise Erro(_("Não consegui iniciar o servidor. Abra o app IP Webcam no celular, toque em 'Start server' e tente de novo."))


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


def limpar():
    """Desfaz o que o Canivety fez no celular: para o app, devolve a tela ao normal e fecha o túnel."""
    adb("shell", "am", "force-stop", APP)
    manter_acordado(False)
    travar_retrato(False)
    adb("forward", "--remove", f"tcp:{PORTA}")


def desligar(msg):
    msg(_("Parando o servidor…"))
    limpar()


# --- janela ---

def pagina():
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk

    class Pagina(Adw.PreferencesPage):
        def __init__(self):
            super().__init__()
            migrar_guarda()
            self.ocupado = self.lendo = self.no_ar = self.sincronizando = self.fechamento = False
            self.evento = None
            pagina = self

            # Preparação: o que falta para a câmera funcionar
            g_prep = Adw.PreferencesGroup(title=_("Preparação"),
                                          description=_("Deixe o app IP Webcam em inglês: o Canivety toca nos textos em inglês dele."))
            self.checar = {}
            for chave, titulo in [("cabo", _("Cabo USB conectado")),
                                  ("depuracao", _("Depuração USB autorizada")),
                                  ("app", _("App IP Webcam instalado no celular"))]:
                linha = Adw.ActionRow(title=titulo)
                linha.icone = Gtk.Image()
                linha.add_prefix(linha.icone)
                linha.estado = Gtk.Label(css_classes=["dim-label"])
                linha.add_suffix(linha.estado)
                self.checar[chave] = linha
                g_prep.add(linha)
            self.loja = Gtk.Button(label=_("Abrir na loja do celular"), valign=Gtk.Align.CENTER, visible=False)
            self.loja.connect("clicked", self.abrir_loja)
            self.checar["app"].add_suffix(self.loja)
            pagina.add(g_prep)

            g_url = Adw.PreferencesGroup(title=_("Para o OBS"),
                                         description=_("No OBS, adicione uma fonte 'Navegador' e cole este endereço"))
            url = Adw.ActionRow(title=URL_VIDEO, title_selectable=True)
            copiar = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER)
            rotular(copiar, _("Copiar endereço"))
            copiar.set_tooltip_text(_("Copiar endereço"))
            copiar.add_css_class("flat")
            copiar.connect("clicked", self.copiar_url)
            url.add_suffix(copiar)
            g_url.add(url)
            pagina.add(g_url)

            g_cam = Adw.PreferencesGroup()
            self.frontal = Adw.SwitchRow(title=_("Câmera frontal"), subtitle=_("Desligado: câmera traseira"), sensitive=False)
            self.frontal.connect("notify::active", self.trocar_camera)
            g_cam.add(self.frontal)
            self.zoom = Adw.ActionRow(title=_("Zoom"), subtitle=_("1x a 5x. Volta a 1x ao reiniciar o servidor"), sensitive=False)
            self.escala = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 5, 0.1)
            self.escala.set_size_request(220, -1)
            self.escala.set_valign(Gtk.Align.CENTER)
            self.escala.set_draw_value(True)
            self.escala.set_format_value_func(lambda _s, v: f"{v:.1f}x")
            rotular(self.escala, _("Zoom da câmera"))
            self.escala.connect("value-changed", self.trocar_zoom)
            self.zoom.add_suffix(self.escala)
            g_cam.add(self.zoom)
            self.zoom_pendente, self.zoom_ate = None, 0
            pagina.add(g_cam)

            g_acao = Adw.PreferencesGroup()
            self.botao = Gtk.Button(label=_("Verificando…"), sensitive=False)
            self.botao.add_css_class("pill")
            self.botao.connect("clicked", self.clicar)
            self.cancel_btn = Gtk.Button(label=_("Cancelar"), visible=False)
            self.cancel_btn.connect("clicked", self.pedir_cancelar)
            self.spinner = Gtk.Spinner()
            self.aviso = Gtk.Label(wrap=True, margin_top=8)
            caixa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            for w in (self.botao, self.cancel_btn, self.spinner, self.aviso):
                caixa.append(w)
            g_acao.add(caixa)
            pagina.add(g_acao)

            # Detalhes técnicos: recolhido, para quem quer ver o que está acontecendo
            g_det = Adw.PreferencesGroup()
            det = Adw.ExpanderRow(title=_("Detalhes técnicos"))
            self.linhas = {}
            for chave, titulo in [("aparelho", _("Celular")), ("bateria", _("Bateria do celular")),
                                  ("tunel", _("Túnel USB")), ("servidor", _("Servidor IP Webcam")),
                                  ("video", _("Vídeo"))]:
                self.linhas[chave] = Adw.ActionRow(title=titulo, subtitle="…")
                det.add_row(self.linhas[chave])
            g_det.add(det)
            pagina.add(g_det)

            self.connect("map", self.ao_mapear)
            GLib.timeout_add_seconds(3, self.atualizar)

        def dizer(self, texto):
            """Mostra a mensagem na página e a fala para o leitor de tela."""
            self.aviso.set_label(texto)
            if texto:
                anunciar(self.aviso, texto)

        def ao_mapear(self, _w):
            raiz = self.get_root()
            if raiz is not None and not self.fechamento:  # uma vez só: ao fechar a janela, devolve a tela do celular
                self.fechamento = True
                raiz.connect("close-request", self.ao_fechar)
            self.atualizar()

        def ao_fechar(self, _janela):
            if os.path.exists(GUARDA):
                manter_acordado(False)
            return False

        def atualizar(self):
            # só consulta o celular enquanto a página está visível
            if self.get_mapped() and not (self.ocupado or self.lendo):
                self.lendo = True
                threading.Thread(target=self.consultar, daemon=True).start()
            return True

        def consultar(self):
            e = estado()
            # guarda de uma sessão anterior com o servidor parado: devolve a tela do celular ao normal
            if not e["servidor"] and not self.ocupado and os.path.exists(GUARDA):
                manter_acordado(False)
                if not os.path.exists(GUARDA):
                    GLib.idle_add(self.dizer, _("Configuração de tela do celular restaurada."))
            GLib.idle_add(self.mostrar, e)

        def mostrar(self, e):
            self.lendo = False
            l = self.linhas
            if e["aparelho"] == "device":
                celular = _("{m} · conectado").format(m=e["modelo"])
            elif e["aparelho"] is None:
                celular = msg_adb(e.get("falha_adb")) or _("Não encontrado: conecte o cabo")
            else:
                celular = _("Aguardando autorização no celular")
            l["aparelho"].set_subtitle(celular + (_(" · tela {t}").format(t=e["tela"]) if "tela" in e else ""))
            l["bateria"].set_subtitle(e.get("bateria", "—"))
            l["tunel"].set_subtitle(_("Ativo na porta {p}").format(p=PORTA) if e["tunel"] else _("Inativo"))
            l["servidor"].set_subtitle(_("No ar") if e["servidor"] else _("Parado"))
            if e["servidor"]:
                r = e.get("resolucao")
                tam = f"{r[0]}x{r[1]}" if r else "?"
                l["video"].set_subtitle(_("{r} · qualidade {q} · {n} conexão(ões) de vídeo").format(
                    r=tam, q=e["qualidade"], n=e["conexoes"]))
            else:
                l["video"].set_subtitle("—")

            for chave, (ok, dica) in e["checklist"].items():
                linha = self.checar[chave]
                linha.icone.set_from_icon_name({True: "emblem-ok-symbolic", False: "dialog-warning-symbolic",
                                                None: "content-loading-symbolic"}[ok])
                linha.estado.set_label({True: _("Pronto"), False: _("Falta"), None: "…"}[ok])
                linha.set_subtitle(dica if ok is False else "")
            self.loja.set_visible(e["checklist"]["app"][0] is False and e["aparelho"] == "device")
            pronto_para_ligar = e["aparelho"] == "device" and e["checklist"]["app"][0] is True

            self.no_ar = e["servidor"]
            self.frontal.set_sensitive(self.no_ar and not self.ocupado)
            self.frontal.set_subtitle(_("Ligado: câmera frontal") if e.get("frontal") else _("Desligado: câmera traseira"))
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
                self.botao.set_label(_("Desligar câmera") if self.no_ar else _("Ligar câmera"))
                for c, a in (("destructive-action", self.no_ar), ("suggested-action", not self.no_ar)):
                    (self.botao.add_css_class if a else self.botao.remove_css_class)(c)
                self.botao.set_sensitive(self.no_ar or pronto_para_ligar)

        def trocar_camera(self, chave, _p):
            if self.sincronizando:
                return
            sim = chave.get_active()
            chave.set_sensitive(False)

            def trabalho():
                ok = camera_frontal(sim)
                GLib.idle_add(self.dizer, "" if ok else _("O app não respondeu à troca de câmera."))
                GLib.idle_add(self.atualizar)
            threading.Thread(target=trabalho, daemon=True).start()

        def trocar_zoom(self, escala):
            escala.update_property([Gtk.AccessibleProperty.VALUE_TEXT], [texto_zoom(escala.get_value())])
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
                self.dizer, "" if zoom(x) else _("O app não respondeu ao zoom.")), daemon=True).start()
            return False

        def copiar_url(self, _b):
            self.get_clipboard().set(URL_VIDEO)
            self.dizer(_("Endereço copiado."))

        def abrir_loja(self, _b):
            def trabalho():
                adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", f"market://details?id={APP}")
                GLib.idle_add(self.dizer, _("Abri a loja no celular. Toque em Instalar e depois volte aqui."))
            threading.Thread(target=trabalho, daemon=True).start()

        def pedir_cancelar(self, _b):
            if self.evento is not None:
                self.evento.set()
                self.cancel_btn.set_sensitive(False)
                self.dizer(_("Cancelando…"))

        def clicar(self, _b):
            ligando = not self.no_ar
            self.ocupado = True
            self.botao.set_sensitive(False)
            self.spinner.start()
            self.evento = threading.Event()
            self.cancel_btn.set_visible(ligando)

            def avisar(m):
                GLib.idle_add(self.dizer, m)

            def trabalho():
                try:
                    if ligando:
                        ligar(avisar, self.evento)
                        fim = _("Câmera ligada. No OBS, use o endereço acima.")
                    else:
                        desligar(avisar)
                        fim = _("Câmera desligada.")
                except Erro as ex:
                    fim = str(ex)
                GLib.idle_add(self.terminou, fim)
            threading.Thread(target=trabalho, daemon=True).start()

        def terminou(self, fim):
            self.ocupado = False
            self.spinner.stop()
            self.cancel_btn.set_visible(False)
            self.cancel_btn.set_sensitive(True)
            self.evento = None
            self.dizer(fim)
            self.atualizar()

    return Pagina()


def teste():
    assert ler_aparelho("List of devices attached\nabc12345\tdevice usb:1-3 model:M2102J20SG device:vayu\n") == ("device", "M2102J20SG")
    assert ler_aparelho("List of devices attached\n\n") == (None, None)
    assert ler_aparelho("List of devices attached\nabc\tunauthorized\n") == ("unauthorized", "abc")
    dois = "List of devices attached\nA\tunauthorized model:X\nB\tdevice model:Y\n"
    assert escolher(dois) == ("B", "device", "Y") and ler_aparelho(dois) == ("device", "Y")
    assert escolher("List of devices attached\nA\tunauthorized model:X\n") == ("A", "unauthorized", "X")
    assert ler_bateria("  USB powered: true\n  level: 48\n") == "48% · carregando"
    assert ler_bateria("  AC powered: false\n  USB powered: false\n  level: 80\n") == "80%"
    assert ler_tela("isKeyguardShowing=true\nmWakefulness=Awake") == "bloqueada"
    assert ler_tela("mWakefulness=Asleep") == "apagada" and ler_tela("mWakefulness=Awake isKeyguardShowing=false") == "acesa"
    assert valor_zoom(1) == 100 and valor_zoom(2) == 199 and valor_zoom(5) == 496
    assert texto_zoom(2) == "2,0 vezes"
    assert coordenadas_swipe("Physical size: 1080x2400", 0.83, 0.21) == ("540", "1992", "540", "504")
    assert coordenadas_swipe("sem tamanho", 0.83, 0.21) is None
    sof = b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x11\x08\x04\x38\x07\x80" + b"\x00" * 10
    assert jpeg_tamanho(sof) == (1920, 1080)
    assert jpeg_tamanho(b"nao e jpeg") is None
    # checklist a partir de saídas simuladas do adb
    pronto_ = checklist(escolher("List of devices attached\nabc\tdevice model:X\n"),
                        ler_app("package:com.pas.webcam\n"))
    assert [ok for ok, _d in pronto_.values()] == [True, True, True]
    sem_cabo = checklist(escolher("List of devices attached\n\n"), None)
    assert sem_cabo["cabo"][0] is False and sem_cabo["depuracao"][0] is None and sem_cabo["app"][0] is None
    nao_auth = checklist(escolher("List of devices attached\nabc\tunauthorized\n"), None)
    assert nao_auth["depuracao"][0] is False and nao_auth["depuracao"][1] and nao_auth["app"][0] is None
    assert ler_app("package:com.outro.app\n") is False
    assert msg_adb("travado").endswith("'adb kill-server' e tente de novo.")
    assert msg_adb(None) is None
    # migração da guarda: só move quando o novo não existe
    with tempfile.TemporaryDirectory() as d:
        antiga, nova = os.path.join(d, "velho", "stay_on"), os.path.join(d, "novo", "webcam_stay_on")
        os.makedirs(os.path.dirname(antiga))
        with open(antiga, "w") as f:
            f.write("1")
        migrar_guarda(antiga, nova)
        assert not os.path.exists(antiga) and open(nova).read() == "1"
        os.makedirs(os.path.dirname(antiga), exist_ok=True)
        with open(antiga, "w") as f:
            f.write("9")
        migrar_guarda(antiga, nova)
        assert os.path.exists(antiga) and open(nova).read() == "1"
    # cancelamento: sem tocar no celular real (adb e guarda trocados por falsos) devolve Erro("Cancelado")
    global adb, _serial, GUARDA, GUARDA_ANTIGA
    real, guarda_real, antiga_real = adb, GUARDA, GUARDA_ANTIGA
    with tempfile.TemporaryDirectory() as d:
        try:
            adb = lambda *a, **k: "List of devices attached\nX\tdevice model:Y\n" if a[:1] == ("devices",) else ""
            GUARDA, GUARDA_ANTIGA = os.path.join(d, "guarda"), os.path.join(d, "antiga")
            cancelar = threading.Event()
            cancelar.set()
            try:
                ligar(lambda m: None, cancelar)
                raise AssertionError("deveria cancelar")
            except Erro as ex:
                assert str(ex) == "Cancelado"
        finally:
            adb, _serial, GUARDA, GUARDA_ANTIGA = real, None, guarda_real, antiga_real
    print("ok")


USO = _("uso: canivety webcam status [--json] | ligar | on | desligar | off")


def cli(args):
    cmd = args[0] if args else ""
    if cmd in ("-h", "--help"):
        print(USO)
        sys.exit(0)
    if cmd in ("status", "--json"):
        print(json.dumps(estado(), ensure_ascii=False, indent=1))
        sys.exit(0)
    acao = {"ligar": ligar, "on": ligar, "desligar": desligar, "off": desligar}.get(cmd)
    if acao is None:
        print(USO, file=sys.stderr)
        sys.exit(2)
    try:
        if acao is ligar:
            ligar(print, threading.Event())
        else:
            desligar(print)
        print("ok")
    except Erro as ex:
        print(str(ex), file=sys.stderr)
        sys.exit(1)
    sys.exit(0)
