"""Módulo Energia: tampa do notebook, apagar a tela e suspender por inatividade (KDE, GNOME e outros)."""
import os
import re
import subprocess
import sys
import threading

from comum import _, ambiente, anunciar, erro_legivel, rotular, saida

NOME = "Energia"
DESCRICAO = "Escolhe o que acontece ao fechar a tampa e quando a tela apaga ou o computador suspende."
ICONE = "battery-symbolic"
REQUISITOS = []
CATEGORIA = "avancado"

ARQ_TAMPA = "/etc/systemd/logind.conf.d/90-canivety-tampa.conf"
CONTEUDO_TAMPA = ("[Login]\\nHandleLidSwitch=ignore\\nHandleLidSwitchExternalPower=ignore\\n"
                  "HandleLidSwitchDocked=ignore\\n")  # \n escrito para o printf
TEMPOS = [0, 1, 2, 5, 10, 15, 30, 60]  # minutos; 0 = nunca
CHAVES = ("tampa", "tela", "tomada", "bateria")
# perfis do PowerDevil (KDE) que cada ajuste mexe
PERFIS_KDE = {"tela": ("AC", "Battery", "LowBattery"), "tomada": ("AC",), "bateria": ("Battery", "LowBattery")}
PERFIS_LEITURA = {"tela": "AC", "tomada": "AC", "bateria": "Battery"}
GN_POWER = "org.gnome.settings-daemon.plugins.power"


# ---------- KDE (PowerDevil: ~/.config/powerdevilrc) ----------

def _kde(perfil, grupo, chave, valor=None, arquivo="powerdevilrc"):
    base = ["--file", arquivo, "--group", perfil, "--group", grupo, "--key", chave]
    if valor is None:
        return ["kwriteconfig6", *base, "--delete"]
    return ["kwriteconfig6", *base, "--type", "bool" if valor in ("true", "false") else "int", str(valor)]


def comandos_kde(mudancas, arquivo="powerdevilrc"):
    cmds = []
    for chave, v in mudancas.items():
        if chave == "tampa":
            for p in ("AC", "Battery", "LowBattery"):
                cmds.append(_kde(p, "SuspendAndShutdown", "LidAction", 0 if v == "nada" else None, arquivo))
            continue
        for p in PERFIS_KDE[chave]:
            if chave == "tela":
                grupo, onoff, seg = "Display", "TurnOffDisplayWhenIdle", "TurnOffDisplayIdleTimeoutSec"
                cmds.append(_kde(p, grupo, onoff, None if v == "padrao" else "false" if v == 0 else "true", arquivo))
            else:
                grupo, onoff, seg = "SuspendAndShutdown", "AutoSuspendAction", "AutoSuspendIdleTimeoutSec"
                cmds.append(_kde(p, grupo, onoff, None if v == "padrao" else 0 if v == 0 else 1, arquivo))
            cmds.append(_kde(p, grupo, seg, None if v in ("padrao", 0) else v * 60, arquivo))
    if mudancas and arquivo == "powerdevilrc":  # pede ao PowerDevil que releia o arquivo
        cmds.append(["busctl", "--user", "call", "org.kde.Solid.PowerManagement", "/org/kde/Solid/PowerManagement",
                     "org.kde.Solid.PowerManagement", "reparseConfiguration"])
    return cmds


def ler_kde(arquivo="powerdevilrc"):
    def ler(perfil, grupo, chave):
        return saida(["kreadconfig6", "--file", arquivo, "--group", perfil, "--group", grupo, "--key", chave]) or ""

    estado = {"tampa": "nada" if ler("AC", "SuspendAndShutdown", "LidAction") == "0" else "padrao"}
    for chave, perfil in PERFIS_LEITURA.items():
        grupo, onoff, seg, parou = (("Display", "TurnOffDisplayWhenIdle", "TurnOffDisplayIdleTimeoutSec", "false")
                                    if chave == "tela" else
                                    ("SuspendAndShutdown", "AutoSuspendAction", "AutoSuspendIdleTimeoutSec", "0"))
        segundos = ler(perfil, grupo, seg)
        estado[chave] = 0 if ler(perfil, grupo, onoff) == parou else int(segundos) // 60 if segundos.isdigit() else "padrao"
    return estado


# ---------- GNOME (gsettings) ----------

def comandos_gnome(mudancas):
    cmds = []
    for chave, v in mudancas.items():
        if chave == "tela":
            cmds.append(["gsettings", "reset", "org.gnome.desktop.session", "idle-delay"] if v == "padrao" else
                        ["gsettings", "set", "org.gnome.desktop.session", "idle-delay", f"uint32 {v * 60}"])
        elif chave in ("tomada", "bateria"):
            nome = "ac" if chave == "tomada" else "battery"
            tipo, tempo = f"sleep-inactive-{nome}-type", f"sleep-inactive-{nome}-timeout"
            if v == "padrao":
                cmds += [["gsettings", "reset", GN_POWER, tipo], ["gsettings", "reset", GN_POWER, tempo]]
            else:
                cmds.append(["gsettings", "set", GN_POWER, tipo, "nothing" if v == 0 else "suspend"])
                if v:
                    cmds.append(["gsettings", "set", GN_POWER, tempo, f"{v * 60}"])
    return cmds


def ler_gnome():
    def numero(esquema, chave):
        achado = re.search(r"\d+", saida(["gsettings", "get", esquema, chave]) or "")
        return int(achado.group()) if achado else None

    atraso = numero("org.gnome.desktop.session", "idle-delay")
    estado = {"tela": "padrao" if atraso is None else atraso // 60}
    for chave, nome in (("tomada", "ac"), ("bateria", "battery")):
        tipo = saida(["gsettings", "get", GN_POWER, f"sleep-inactive-{nome}-type"]) or ""
        tempo = numero(GN_POWER, f"sleep-inactive-{nome}-timeout")
        estado[chave] = 0 if "nothing" in tipo else tempo // 60 if tempo else "padrao"
    return estado


# ---------- tampa fora do KDE (systemd-logind, precisa de administrador) ----------

def comando_logind(valor):
    """valor 'nada' cria a regra; 'padrao' remove. Roda com pkexec (pede a senha)."""
    if valor == "nada":
        sh = (f"mkdir -p {os.path.dirname(ARQ_TAMPA)} && printf '{CONTEUDO_TAMPA}' > {ARQ_TAMPA}"
              " && systemctl reload systemd-logind")
    else:
        sh = f"rm -f {ARQ_TAMPA} && systemctl reload systemd-logind"
    return ["pkexec", "sh", "-c", sh]


def tampa_efetiva():
    """O que o systemd-logind faz hoje ao fechar a tampa: 'nada' ou 'padrao' (None se não deu para ler)."""
    texto = saida(["busctl", "get-property", "org.freedesktop.login1", "/org/freedesktop/login1",
                    "org.freedesktop.login1.Manager", "HandleLidSwitch"])
    return None if texto is None else "nada" if '"ignore"' in texto else "padrao"


# ---------- juntando tudo ----------

def ler_estado(de):
    estado = ler_kde() if de == "kde" else ler_gnome() if de == "gnome" else {}
    if de != "kde":
        efetiva = tampa_efetiva()
        if efetiva:
            estado["tampa"] = efetiva
    return estado


def comandos(de, mudancas):
    if de == "kde":
        return comandos_kde(mudancas)
    cmds = comandos_gnome(mudancas) if de == "gnome" else []
    if "tampa" in mudancas:
        cmds.append(comando_logind(mudancas["tampa"]))
    return cmds


def aplicar(de, mudancas):
    """Roda os comandos; devolve um aviso (ou '') se a tampa não ficou como pedido."""
    for argv in comandos(de, mudancas):
        r = subprocess.run(argv, capture_output=True, text=True, timeout=120)
        if r.returncode:
            raise RuntimeError(r.stderr.strip() or r.stdout.strip() or argv[0])
    if de != "kde" and "tampa" in mudancas and tampa_efetiva() not in (None, mudancas["tampa"]):
        return _("Outra regra do sistema (em /etc/systemd/logind.conf.d) está mudando o efeito da tampa.")
    return ""


def texto_tempo(v):
    if v == "padrao":
        return _("Padrão do sistema")
    return _("Nunca") if v == 0 else _("1 minuto") if v == 1 else _("1 hora") if v == 60 else _("{n} minutos").format(n=v)


def pagina():
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk

    class Pagina(Adw.PreferencesPage):
        def __init__(self):
            super().__init__()
            self.de = ambiente()
            self.estado = ler_estado(self.de)
            self.linhas = {}
            grupo = Adw.PreferencesGroup(title=_("Tampa e tela"))
            if "tampa" in self.estado:
                self.opcoes_tampa = ["padrao", "nada"]
                tampa = Adw.ComboRow(title=_("Ao fechar a tampa"), model=Gtk.StringList.new(
                    [_("Padrão (suspender)"), _("Não fazer nada")]),
                    selected=self.opcoes_tampa.index(self.estado["tampa"]))
                rotular(tampa, _("O que fazer ao fechar a tampa"))
                tampa.connect("notify::selected", lambda *_a: self.atualizar())
                self.linhas["tampa"] = (tampa, self.opcoes_tampa)
                grupo.add(tampa)
            if self.de in ("kde", "gnome"):
                grupo.add(self.combo("tela", _("Apagar a tela após")))
                grupo2 = Adw.PreferencesGroup(title=_("Suspender por inatividade"))
                grupo2.add(self.combo("tomada", _("Na tomada")))
                grupo2.add(self.combo("bateria", _("Na bateria")))
            else:
                grupo.set_description(_("Neste ambiente só a tampa pode ser mudada pelo Canivety."))
                grupo2 = None
            self.add(grupo)
            if grupo2:
                self.add(grupo2)

            self.comandos = Gtk.Label(xalign=0, selectable=True, wrap=True, css_classes=["monospace", "dim-label"])
            ver = Adw.ExpanderRow(title=_("Ver os comandos que serão executados"))
            ver.add_row(self.comandos)
            self.mensagem = Gtk.Label(wrap=True, xalign=0)
            self.botao = Gtk.Button(label=_("Aplicar"), halign=Gtk.Align.END, css_classes=["suggested-action", "pill"])
            self.botao.connect("clicked", lambda _b: self.gravar())
            volta = Gtk.Button(label=_("Voltar tudo ao padrão"), halign=Gtk.Align.END)
            volta.connect("clicked", lambda _b: self.gravar(padrao=True))
            caixa = Gtk.Box(spacing=8, halign=Gtk.Align.END)
            caixa.append(volta)
            caixa.append(self.botao)
            rodape = Adw.PreferencesGroup()
            rodape.add(ver)
            rodape.add(self.mensagem)
            rodape.add(caixa)
            self.add(rodape)
            self.atualizar()

        def combo(self, chave, titulo):
            atual = self.estado.get(chave, "padrao")
            opcoes = ["padrao", *TEMPOS] + ([atual] if atual not in ["padrao", *TEMPOS] else [])
            linha = Adw.ComboRow(title=titulo, model=Gtk.StringList.new([texto_tempo(o) for o in opcoes]),
                                 selected=opcoes.index(atual))
            rotular(linha, titulo)
            linha.connect("notify::selected", lambda *_a: self.atualizar())
            self.linhas[chave] = (linha, opcoes)
            return linha

        def mudancas(self, padrao=False):
            achadas = {}
            for chave, (linha, opcoes) in self.linhas.items():
                novo = "padrao" if padrao else opcoes[linha.get_selected()]
                if padrao or novo != self.estado.get(chave, "padrao"):
                    achadas[chave] = novo
            return achadas

        def atualizar(self):
            ms = self.mudancas()
            self.botao.set_sensitive(bool(ms))
            self.comandos.set_text("\n".join(" ".join(c) for c in comandos(self.de, ms)) or _("Nada a mudar."))

        def gravar(self, padrao=False):
            ms = self.mudancas(padrao)
            self.botao.set_sensitive(False)

            def trabalho():
                try:
                    aviso = aplicar(self.de, ms)
                    msg = _("Ajustes aplicados.") + (" " + aviso if aviso else "")
                except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                    msg = _("Não consegui aplicar: {e}").format(e=erro_legivel(e))
                GLib.idle_add(self.terminou, msg)

            threading.Thread(target=trabalho, daemon=True).start()

        def terminou(self, msg):
            self.estado = ler_estado(self.de)
            for chave, (linha, opcoes) in self.linhas.items():
                if self.estado.get(chave, "padrao") in opcoes:
                    linha.set_selected(opcoes.index(self.estado.get(chave, "padrao")))
            self.mensagem.set_text(msg)
            anunciar(self, msg)
            self.atualizar()
            return False

    return Pagina()


USO = _("uso: canivety energia estado | definir [tampa=padrao|nada] [tela=N] [tomada=N] [bateria=N] [--simular]\n"
        "  N é em minutos; 0 = nunca; padrao = volta ao padrão do sistema.")


def _sair(msg, codigo):
    print(msg, file=sys.stderr)
    sys.exit(codigo)


def interpretar(pares):
    """['tela=10', 'tampa=nada'] -> {'tela': 10, 'tampa': 'nada'}; ValueError se algo for inválido."""
    achadas = {}
    for par in pares:
        chave, _sep, valor = par.partition("=")
        if chave == "tampa" and valor in ("padrao", "nada"):
            achadas[chave] = valor
        elif chave in ("tela", "tomada", "bateria") and (valor == "padrao" or valor.isdigit()):
            achadas[chave] = valor if valor == "padrao" else int(valor)
        else:
            raise ValueError(par)
    return achadas


def cli(args):
    if args[:1] in (["-h"], ["--help"]):
        print(USO)
        sys.exit(0)
    de = ambiente()
    simular = "--simular" in args
    args = [a for a in args if a != "--simular"]
    if args == ["estado"]:
        print(_("Área de trabalho: {d}").format(d=de))
        for chave, v in ler_estado(de).items():
            print(f"{chave}={v}")
    elif args[:1] == ["definir"] and len(args) > 1:
        try:
            ms = interpretar(args[1:])
        except ValueError as e:
            _sair(_("Valor inválido: {v}").format(v=e) + "\n" + USO, 2)
        if simular:
            print("\n".join(" ".join(c) for c in comandos(de, ms)))
            return
        try:
            aviso = aplicar(de, ms)
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            _sair(erro_legivel(e), 1)
        if aviso:
            print(aviso, file=sys.stderr)
    else:
        _sair(USO, 2)


def teste():
    assert interpretar(["tela=10", "tampa=nada", "tomada=padrao"]) == {"tela": 10, "tampa": "nada", "tomada": "padrao"}
    for ruim in ("tampa=suspender", "tela=-1", "tela", "x=1"):
        try:
            interpretar([ruim])
            assert False, ruim
        except ValueError:
            pass
    assert comandos_gnome({"tela": 10}) == [["gsettings", "set", "org.gnome.desktop.session", "idle-delay",
                                             "uint32 600"]]
    assert comandos_gnome({"tomada": 0}) == [["gsettings", "set", GN_POWER, "sleep-inactive-ac-type", "nothing"]]
    assert len(comandos_gnome({"bateria": 15})) == 2 and len(comandos_gnome({"bateria": "padrao"})) == 2
    assert comandos("outro", {"tela": 5}) == [] and comandos("outro", {"tampa": "nada"})[0][0] == "pkexec"
    assert "90-canivety-tampa.conf" in comando_logind("padrao")[-1] and "ignore" in comando_logind("nada")[-1]
    assert texto_tempo(60) == "1 hora" and texto_tempo(10) == "10 minutos" and texto_tempo(0) == "Nunca"
