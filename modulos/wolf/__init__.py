"""Módulo Wolf: prepara o serviço Wolf (streaming com Moonlight) e abre o painel da GPU (GJS, em app.js nesta pasta).

shortcut: o painel abre em janela própria porque é GJS; portar para Python só se valer o esforço (1167 linhas).
"""
import json
import os
import subprocess
import sys
import threading

from comum import _, anunciar, erro_legivel, rotular

NOME = _("Wolf (jogos)")
DESCRICAO = _("Painel para quem usa o Wolf para transmitir jogos (Moonlight) e acompanhar a placa NVIDIA.")
ICONE = "applications-games-symbolic"
REQUISITOS = ["gjs"]
CATEGORIA = "avancado"
SEM_FLATPAK = True  # o painel (GJS) e o helper ficam nesta pasta, que o host não enxerga a partir do sandbox

AQUI = os.path.dirname(os.path.abspath(__file__))
HELPER = "/usr/libexec/wolf-gnome-gui-helper"
INSTALADOR = os.path.join(AQUI, "install-helper.sh")
SITE = "https://github.com/games-on-whales/wolf"
USO = "uso: canivety wolf abrir|open | status [--json] | instalar-helper | --help"


def abrir():
    subprocess.Popen(["gjs", "-m", os.path.join(AQUI, "app.js")], start_new_session=True)


def servico():
    try:
        return subprocess.run(["systemctl", "is-active", "wolf.service"], capture_output=True, text=True,
                              timeout=5).stdout.strip() or "desconhecido"
    except (OSError, subprocess.TimeoutExpired):
        return "desconhecido"


def wolf_instalado():
    try:
        return subprocess.run(["systemctl", "cat", "wolf.service"], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def helper_instalado():
    return os.access(HELPER, os.X_OK)


def passos(wolf, ativo, helper):
    """(título, pronto) de cada passo da preparação. Pura: testável sem systemd."""
    return [(_("Wolf instalado"), wolf), (_("Serviço wolf.service rodando"), ativo), (_("Helper instalado"), helper)]


def resumo_erro(erro):
    """Última linha do stderr, sem jargão de D-Bus."""
    linhas = erro.splitlines()
    return erro_legivel(linhas[-1]) if linhas else _("cancelado ou sem permissão")


def instalar_helper(capturar=True):
    """Roda o instalador como root (pede senha pelo Polkit). Devolve (código, erro)."""
    try:
        r = subprocess.run(["pkexec", "bash", INSTALADOR], capture_output=capturar, text=True)
    except OSError as e:
        return 1, str(e)
    return r.returncode, (r.stderr or "").strip()


def pagina():
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk

    comando = f"sudo bash {INSTALADOR}"

    class Pagina(Adw.PreferencesPage):
        def __init__(self):
            super().__init__()
            g = Adw.PreferencesGroup(title=_("Preparação"))
            self.wolf = Adw.ActionRow(title=_("Wolf instalado"))
            self.site = Gtk.Button(label=_("Abrir site do Wolf"), valign=Gtk.Align.CENTER)
            self.site.connect("clicked", lambda b: Gtk.show_uri(None, SITE, 0))
            self.wolf.add_suffix(self.site)

            self.servico = Adw.ActionRow(title=_("Serviço wolf.service rodando"))

            self.helper = Adw.ActionRow(title=_("Helper instalado"))
            self.girando = Gtk.Spinner(visible=False)
            self.instalar = Gtk.Button(label=_("Instalar helper (pede sua senha)"), valign=Gtk.Align.CENTER)
            self.instalar.add_css_class("suggested-action")
            self.instalar.connect("clicked", self.instalar_clicado)
            self.helper.add_suffix(self.girando)
            self.helper.add_suffix(self.instalar)

            self.terminal = Adw.ExpanderRow(title=_("Prefiro usar o terminal"))
            linha = Adw.ActionRow(title=comando, title_selectable=True)
            copiar = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER, tooltip_text=_("Copiar comando"))
            rotular(copiar, _("Copiar comando"))
            copiar.add_css_class("flat")
            copiar.connect("clicked", lambda b: self.get_clipboard().set(comando))
            linha.add_suffix(copiar)
            self.terminal.add_row(linha)

            for linha in (self.wolf, self.servico, self.helper, self.terminal):
                g.add(linha)
            self.add(g)

            g = Adw.PreferencesGroup()
            self.abrir = Gtk.Button(label=_("Abrir painel Wolf"), halign=Gtk.Align.CENTER)
            self.abrir.add_css_class("pill")
            self.abrir.add_css_class("suggested-action")
            self.abrir.connect("clicked", lambda b: abrir())
            g.add(self.abrir)
            self.add(g)
            self.connect("map", lambda w: self.atualizar())

        def atualizar(self):
            estado = servico()
            wolf, ativo, helper = [p for _t, p in passos(wolf_instalado(), estado == "active", helper_instalado())]
            self.wolf.set_subtitle(_("Pronto") if wolf else _("Falta: instale o Wolf pelo site do projeto."))
            self.servico.set_subtitle(_("Pronto") if ativo else _("Falta: serviço parado (estado: {e})").format(e=estado))
            self.helper.set_subtitle(_("Pronto") if helper else _("Falta: clique em Instalar helper."))
            self.site.set_visible(not wolf)
            self.instalar.set_visible(not helper)
            self.abrir.set_sensitive(wolf)
            self.abrir.set_tooltip_text("" if wolf else _("Instale o Wolf antes de abrir o painel."))

        def instalar_clicado(self, botao):
            botao.set_sensitive(False)
            self.girando.set_visible(True)
            self.girando.start()
            anunciar(self, _("Instalando o helper. Confirme a senha quando pedir."))

            def trabalhar():
                codigo, erro = instalar_helper()
                GLib.idle_add(self.terminou, botao, codigo, erro)

            threading.Thread(target=trabalhar, daemon=True).start()

        def terminou(self, botao, codigo, erro):
            self.girando.stop()
            self.girando.set_visible(False)
            botao.set_sensitive(True)
            if codigo == 0:
                texto = _("Helper instalado.")
            else:
                texto = _("Não foi possível instalar o helper: {e}").format(e=resumo_erro(erro))
            self.atualizar()
            self.add_toast(Adw.Toast(title=texto))
            anunciar(self, texto)
            return False

    return Pagina()


def cli(args):
    comando = args[0] if args else ""
    if comando in ("-h", "--help"):
        print(USO)
    elif comando in ("abrir", "open"):
        if not wolf_instalado():
            sys.exit(_("Wolf não instalado. Veja: {s}").format(s=SITE))
        try:
            abrir()
        except OSError as e:
            sys.exit(_("Não foi possível abrir o painel: {e}").format(e=e))
    elif comando == "status":
        estado = servico()
        wolf, helper = wolf_instalado(), helper_instalado()
        if "--json" in args[1:]:
            print(json.dumps({"wolf_instalado": wolf, "servico": estado, "helper_instalado": helper}))
        else:
            sim_nao = lambda x: _("sim") if x else _("não")
            print(_("Wolf instalado: {w}\nServiço wolf.service: {s}\nHelper instalado: {h}").format(
                w=sim_nao(wolf), s=estado, h=sim_nao(helper)))
        sys.exit(0 if wolf and estado == "active" and helper else 1)
    elif comando == "instalar-helper":
        codigo, erro = instalar_helper(capturar=False)
        if codigo:
            sys.exit(_("Não foi possível instalar o helper: {e}").format(e=resumo_erro(erro)))
    else:
        print(USO, file=sys.stderr)
        sys.exit(2)


def teste():
    assert os.path.isfile(os.path.join(AQUI, "app.js")) and os.path.isfile(os.path.join(AQUI, "helper.py"))
    assert [p for _t, p in passos(True, False, True)] == [True, False, True]
    assert [p for _t, p in passos(False, False, False)] == [False, False, False]
    assert resumo_erro("linha antiga\nGDBus.Error:org.bluez.Error.Failed: Não deu") == "Não deu"
    assert resumo_erro("simples") == "simples"
