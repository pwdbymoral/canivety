#!/usr/bin/python3
"""Canivety: uma janela só, com módulos que cada pessoa liga e desliga.

Uso: canivety.py                  abre a janela
     canivety.py <módulo> ...     comando de terminal do módulo (ex.: webcam status)
     canivety.py --teste          autoteste de todos os módulos

Um módulo é um arquivo (ou pasta) em modulos/ com NOME, DESCRICAO, ICONE, REQUISITOS (binários que
precisa), pagina() -> widget Adw, e opcionalmente cli(args) e teste().
"""
import importlib
import json
import os
import pkgutil
import shutil
import sys

import modulos

CONFIG = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "canivety", "config.json")


def descobrir():
    achados = {}
    for m in pkgutil.iter_modules(modulos.__path__):
        try:
            achados[m.name] = importlib.import_module(f"modulos.{m.name}")
        except Exception as e:  # um módulo quebrado não derruba os outros
            print(f"módulo {m.name} ignorado: {e}", file=sys.stderr)
    return achados


def carregar():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return set(json.load(f)["ativos"])
    except (OSError, ValueError, KeyError):
        return set()  # primeira vez: tudo desligado, a pessoa escolhe


def salvar(ativos):
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump({"ativos": sorted(ativos)}, f)


def faltando(m):
    return [r for r in m.REQUISITOS if not shutil.which(r)]


def janela(mods):
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gtk

    class Janela(Adw.ApplicationWindow):
        def __init__(self, app):
            super().__init__(application=app, title="Canivety", default_width=920, default_height=720)
            self.ativos = carregar() & set(mods)
            self.paginas = {}
            self.reconstruindo = False
            self.lista = Gtk.ListBox(css_classes=["navigation-sidebar"])
            self.lista.connect("row-selected", self.escolher)
            lateral = Adw.ToolbarView(content=self.lista)
            lateral.add_top_bar(Adw.HeaderBar())
            self.pilha = Gtk.Stack()
            self.pilha.add_named(self.pagina_modulos(), "")
            self.conteudo = Adw.NavigationPage(title="Módulos")
            vista = Adw.ToolbarView(content=self.pilha)
            vista.add_top_bar(Adw.HeaderBar())
            self.conteudo.set_child(vista)
            divisao = Adw.NavigationSplitView(sidebar=Adw.NavigationPage(title="Canivety", child=lateral),
                                              content=self.conteudo)
            self.set_content(divisao)
            self.montar_lista("")

        def pagina_modulos(self):
            pagina = Adw.PreferencesPage()
            g = Adw.PreferencesGroup(title="Módulos", description="Ligue só o que você usa.")
            for nome, m in sorted(mods.items()):
                linha = Adw.SwitchRow(title=m.NOME, subtitle=m.DESCRICAO, active=nome in self.ativos)
                f = faltando(m)
                if f:
                    linha.set_subtitle(f"{m.DESCRICAO}\nFalta instalar: {', '.join(f)}")
                linha.connect("notify::active", self.alternar, nome)
                g.add(linha)
            pagina.add(g)
            return pagina

        def alternar(self, linha, _, nome):
            if linha.get_active():
                self.ativos.add(nome)
            else:
                self.ativos.discard(nome)
                if nome in self.paginas:
                    self.pilha.remove(self.paginas.pop(nome))
            salvar(self.ativos)
            self.montar_lista(self.atual)

        def montar_lista(self, selecionar):
            self.reconstruindo = True
            self.lista.remove_all()
            itens = [("", "Módulos", "preferences-system-symbolic")]
            itens += [(n, mods[n].NOME, mods[n].ICONE) for n in sorted(self.ativos)]
            for nome, titulo, icone in itens:
                caixa = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8, margin_start=6, margin_end=6)
                caixa.append(Gtk.Image(icon_name=icone))
                caixa.append(Gtk.Label(label=titulo, xalign=0))
                linha = Gtk.ListBoxRow(child=caixa)
                linha.nome, linha.titulo = nome, titulo
                self.lista.append(linha)
                if nome == selecionar:
                    self.lista.select_row(linha)
            self.reconstruindo = False
            if self.lista.get_selected_row() is None:
                self.lista.select_row(self.lista.get_row_at_index(0))

        atual = ""

        def escolher(self, _, linha):
            if self.reconstruindo or linha is None:
                return
            self.atual = linha.nome
            if self.atual and self.atual not in self.paginas:
                self.paginas[self.atual] = self.criar_pagina(self.atual)
                self.pilha.add_named(self.paginas[self.atual], self.atual)
            self.pilha.set_visible_child_name(self.atual)
            self.conteudo.set_title(linha.titulo)

        def criar_pagina(self, nome):
            m = mods[nome]
            f = faltando(m)
            if f:
                return Adw.StatusPage(title=m.NOME, description=f"Falta instalar: {', '.join(f)}",
                                      icon_name="dialog-warning-symbolic")
            try:
                return m.pagina()
            except Exception as e:
                return Adw.StatusPage(title=m.NOME, description=f"Erro ao abrir o módulo: {e}",
                                      icon_name="dialog-error-symbolic")

    app = Adw.Application(application_id="local.moralzin.Canivety")
    app.connect("activate", lambda a: (a.props.active_window or Janela(a)).present())
    app.run([])


def main(args):
    mods = descobrir()
    if args == ["--teste"]:
        for nome, m in sorted(mods.items()):
            if hasattr(m, "teste"):
                m.teste()
                print(f"{nome}: ok")
    elif args and args[0] in mods and hasattr(mods[args[0]], "cli"):
        mods[args[0]].cli(args[1:])
    elif args:
        sys.exit(f"módulos com terminal: {', '.join(n for n, m in sorted(mods.items()) if hasattr(m, 'cli'))}")
    else:
        janela(mods)


if __name__ == "__main__":
    main(sys.argv[1:])
