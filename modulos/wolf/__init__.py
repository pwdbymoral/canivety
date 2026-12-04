"""Módulo Wolf: atalho para o painel do serviço Wolf e da GPU (GJS, em app.js nesta pasta).

shortcut: o painel abre em janela própria porque é GJS; portar para Python só se valer o esforço (1167 linhas).
"""
import os
import subprocess
import sys

NOME = "Wolf (jogos)"
DESCRICAO = "Painel do serviço Wolf (streaming com Moonlight) e da GPU NVIDIA."
ICONE = "applications-games-symbolic"
REQUISITOS = ["gjs"]

AQUI = os.path.dirname(os.path.abspath(__file__))
HELPER = "/usr/libexec/wolf-gnome-gui-helper"


def abrir():
    subprocess.Popen(["gjs", "-m", os.path.join(AQUI, "app.js")], start_new_session=True)


def servico():
    try:
        return subprocess.run(["systemctl", "is-active", "wolf.service"], capture_output=True, text=True,
                              timeout=5).stdout.strip() or "desconhecido"
    except (OSError, subprocess.TimeoutExpired):
        return "desconhecido"


def pagina():
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gtk

    instalar = f"sudo bash {AQUI}/install-helper.sh"

    class Pagina(Adw.PreferencesPage):
        def __init__(self):
            super().__init__()
            g = Adw.PreferencesGroup(title="Estado")
            self.servico = Adw.ActionRow(title="Serviço wolf.service", subtitle="…")
            self.helper = Adw.ActionRow(title="Helper privilegiado", subtitle="…")
            g.add(self.servico)
            g.add(self.helper)
            self.add(g)
            g = Adw.PreferencesGroup()
            botao = Gtk.Button(label="Abrir painel Wolf", halign=Gtk.Align.CENTER)
            botao.add_css_class("pill")
            botao.add_css_class("suggested-action")
            botao.connect("clicked", lambda _: abrir())
            g.add(botao)
            self.add(g)
            g = Adw.PreferencesGroup(title="Primeira vez", description="Instala o helper que controla o serviço. Cole no terminal:")
            linha = Adw.ActionRow(title=instalar, title_selectable=True)
            copiar = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Copiar")
            copiar.add_css_class("flat")
            copiar.connect("clicked", lambda _: self.get_clipboard().set(instalar))
            linha.add_suffix(copiar)
            g.add(linha)
            self.add(g)
            self.connect("map", lambda _: self.atualizar())

        def atualizar(self):
            self.servico.set_subtitle(servico())
            self.helper.set_subtitle("Instalado" if os.access(HELPER, os.X_OK) else "Não instalado")

    return Pagina()


def cli(args):
    if args[:1] == ["abrir"]:
        abrir()
    elif args[:1] == ["status"]:
        print(f"servico: {servico()}\nhelper: {'instalado' if os.access(HELPER, os.X_OK) else 'nao instalado'}")
    else:
        sys.exit("uso: canivety wolf abrir|status")


def teste():
    assert os.path.isfile(os.path.join(AQUI, "app.js")) and os.path.isfile(os.path.join(AQUI, "helper.py"))
