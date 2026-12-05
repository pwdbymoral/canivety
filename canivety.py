#!/usr/bin/python3
"""Canivety: uma janela só, com módulos que cada pessoa liga e desliga.

Uso: canivety.py                  abre a janela
     canivety.py <módulo> ...     comando de terminal do módulo (ex.: webcam status)
     canivety.py --teste          autoteste de todos os módulos
     canivety.py --help           lista os módulos e os comandos globais

Um módulo é um arquivo (ou pasta) em modulos/ (ou em ~/.local/share/canivety/modulos) com NOME, DESCRICAO,
ICONE, REQUISITOS (binários que precisa), pagina() -> widget Adw, e opcionalmente CATEGORIA ("geral" ou
"avancado"), API (padrão 1), cli(args) e teste().
"""
import gettext
import importlib
import json
import os
import pkgutil
import sys

import comum
import modulos
from comum import _, anunciar, como_instalar, rotular

VERSAO = "0.4.0"
AQUI = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "canivety", "config.json")
EXTERNOS = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "canivety", "modulos")
INICIO, MODULOS = "@inicio", "@modulos"  # nomes reservados das páginas fixas da barra lateral


def descobrir():
    if os.path.isdir(EXTERNOS) and EXTERNOS not in modulos.__path__:
        modulos.__path__.append(EXTERNOS)
    achados = {}
    for m in pkgutil.iter_modules(modulos.__path__):
        try:
            mod = importlib.import_module(f"modulos.{m.name}")
        except Exception as e:  # um módulo quebrado não derruba os outros
            print(_("módulo {n} ignorado: {e}").format(n=m.name, e=e), file=sys.stderr)
            continue
        if comum.NO_FLATPAK and getattr(mod, "SEM_FLATPAK", False):
            continue  # precisa de arquivos do sistema que o sandbox não enxerga
        api = getattr(mod, "API", 1)
        if api > 1:
            print(_("módulo {n} ignorado: precisa da API {a}, o Canivety entende até a 1").format(n=m.name, a=api),
                  file=sys.stderr)
            continue
        achados[m.name] = mod
    return achados


def categoria(m):
    return getattr(m, "CATEGORIA", "geral")


def interpretar(texto):
    """Dados do config.json. Texto inválido ou que não é objeto vira {} (primeira vez ou arquivo corrompido)."""
    try:
        dados = json.loads(texto)
    except ValueError:
        return {}
    return dados if isinstance(dados, dict) else {}


def ler_config():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return interpretar(f.read())
    except (OSError, ValueError):
        return {}


def ativos_de(cfg):
    a = cfg.get("ativos")
    return {x for x in a if isinstance(x, str)} if isinstance(a, list) else set()


def tamanho_de(cfg):
    j = cfg.get("janela")
    if isinstance(j, list) and len(j) == 2 and all(isinstance(v, int) and v > 0 for v in j):
        return tuple(j)
    return (920, 720)


def carregar():
    return ativos_de(ler_config())


def salvar(ativos, **extras):
    dados = ler_config()  # mantém as chaves que não são deste trecho
    dados["ativos"] = sorted(ativos)
    dados.update(extras)
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(dados, f)


def faltando(m):
    return [r for r in m.REQUISITOS if not comum.existe(r)]


def ajuda(mods):
    linhas = [_("Uso: canivety.py [comando | módulo [opções]]"), "", _("Comandos:"),
              _("  --teste     autoteste de todos os módulos"),
              _("  --versao    mostra a versão"),
              _("  --help      mostra esta ajuda"), "", _("Módulos:")]
    for nome, m in sorted(mods.items()):
        terminal = _(" (tem terminal)") if hasattr(m, "cli") else ""
        linhas.append(f"  {nome:<12} {m.NOME}: {m.DESCRICAO}{terminal}")
    return "\n".join(linhas)


def janela(mods):
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gdk, Gio, Gtk

    class Janela(Adw.ApplicationWindow):
        def __init__(self, app):
            cfg = ler_config()
            larg, alt = tamanho_de(cfg)
            super().__init__(application=app, title="Canivety", default_width=larg, default_height=alt)
            self.ativos = carregar() & set(mods)
            self.paginas = {}
            self.chaves = {}  # nome -> SwitchRow da página Módulos
            self.botoes_abrir = {}  # nome -> botão "Abrir"
            self.reconstruindo = False
            self.atual = ""
            Gtk.Window.set_default_icon_name("local.moralzin.Canivety")
            tema = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
            tema.add_search_path(os.path.join(AQUI, "data", "icons"))

            self.lista = Gtk.ListBox(css_classes=["navigation-sidebar"])
            self.lista.connect("row-selected", self.escolher)
            menu = Gio.Menu()
            menu.append(_("Atalhos do teclado"), "win.atalhos")
            menu.append(_("Sobre o Canivety"), "win.sobre")
            menu.append(_("Sair"), "win.sair")
            botao_menu = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu)
            rotular(botao_menu, _("Menu principal"))
            botao_menu.set_tooltip_text(_("Menu principal"))
            cab = Adw.HeaderBar()
            cab.pack_end(botao_menu)
            lateral = Adw.ToolbarView(content=self.lista)
            lateral.add_top_bar(cab)

            self.paginas[INICIO] = self.pagina_inicio()
            self.paginas[MODULOS] = self.pagina_modulos()
            self.pilha = Gtk.Stack()
            for nome, pagina in self.paginas.items():
                self.pilha.add_named(pagina, nome)
            self.conteudo = Adw.NavigationPage(title=_("Início"))
            vista = Adw.ToolbarView(content=self.pilha)
            vista.add_top_bar(Adw.HeaderBar())
            self.conteudo.set_child(vista)
            divisao = Adw.NavigationSplitView(sidebar=Adw.NavigationPage(title="Canivety", child=lateral),
                                              content=self.conteudo)
            self.set_content(divisao)

            self.acoes(app)
            self.connect("close-request", self.ao_fechar)
            ultima = cfg.get("ultima") if isinstance(cfg.get("ultima"), str) else ""
            primeira = not os.path.exists(CONFIG)
            inicial = ultima if not primeira and (ultima in (INICIO, MODULOS) or ultima in self.ativos) else INICIO
            self.montar_lista(inicial)

        def acoes(self, app):
            def acao(nome, funcao, *atalhos):
                a = Gio.SimpleAction.new(nome, None)
                a.connect("activate", lambda *args: funcao())
                self.add_action(a)
                if atalhos:
                    app.set_accels_for_action(f"win.{nome}", list(atalhos))

            acao("sair", self.close, "<Primary>q")
            acao("sobre", self.sobre)
            acao("atalhos", self.atalhos, "F1", "<Primary>question")
            acao("modulos", lambda: self.ir(MODULOS), "<Primary>comma")
            for n in range(1, 10):
                acao(f"ir{n}", lambda n=n: self.ir_item(n), f"<Primary>{n}")

        def pagina_inicio(self):
            pagina = Adw.PreferencesPage()
            g = Adw.PreferencesGroup(title=_("Bem-vindo ao Canivety"), description=_("Escolha o que você quer fazer"))
            for nome, m in sorted(mods.items()):
                if categoria(m) == "avancado":
                    continue
                linha = Adw.ActionRow(title=m.NOME, subtitle=m.DESCRICAO)
                usar = Gtk.Button(label=_("Usar"), valign=Gtk.Align.CENTER)
                usar.connect("clicked", lambda *args, n=nome: self.usar(n))
                linha.add_suffix(usar)
                g.add(linha)
            pagina.add(g)
            return pagina

        def pagina_modulos(self):
            pagina = Adw.PreferencesPage()
            for titulo, avancado in ((_("Principais"), False), (_("Avançados"), True)):
                g = Adw.PreferencesGroup(title=titulo)
                for nome, m in sorted(mods.items()):
                    if (categoria(m) == "avancado") != avancado:
                        continue
                    f = faltando(m)
                    subtitulo = m.DESCRICAO
                    if f:
                        subtitulo += "\n" + _("Falta instalar: {x}").format(x=", ".join(f))
                    linha = Adw.SwitchRow(title=m.NOME, subtitle=subtitulo, active=nome in self.ativos)
                    abrir = Gtk.Button(label=_("Abrir"), valign=Gtk.Align.CENTER, visible=nome in self.ativos)
                    abrir.connect("clicked", lambda *args, n=nome: self.ir(n))
                    linha.add_suffix(abrir)
                    linha.connect("notify::active", self.alternar, nome)
                    self.chaves[nome] = linha
                    self.botoes_abrir[nome] = abrir
                    g.add(linha)
                    for r in f:
                        comando = como_instalar(r)
                        if comando:
                            cmd = Adw.ActionRow(title=comando, title_selectable=True)
                            copiar = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER)
                            rotular(copiar, _("Copiar comando"))
                            copiar.set_tooltip_text(_("Copiar comando"))
                            copiar.connect("clicked", lambda b, t=comando: b.get_clipboard().set_text(t))
                            cmd.add_suffix(copiar)
                            g.add(cmd)
                pagina.add(g)
            return pagina

        def alternar(self, linha, _pspec, nome):
            ligado = linha.get_active()
            if ligado:
                self.ativos.add(nome)
            else:
                self.ativos.discard(nome)
                if nome in self.paginas:
                    self.pilha.remove(self.paginas.pop(nome))
            self.botoes_abrir[nome].set_visible(ligado)
            salvar(self.ativos)
            self.montar_lista(self.atual)

        def usar(self, nome):
            self.chaves[nome].set_active(True)  # liga pelo mesmo caminho do switch
            self.ir(nome)

        def linhas(self):
            todas, i = [], 0
            while (linha := self.lista.get_row_at_index(i)) is not None:
                todas.append(linha)
                i += 1
            return todas

        def montar_lista(self, selecionar):
            self.reconstruindo = True
            self.lista.remove_all()
            itens = [(INICIO, _("Início"), "go-home-symbolic"), (MODULOS, _("Módulos"), "preferences-system-symbolic")]
            itens += [(n, mods[n].NOME, mods[n].ICONE) for n in sorted(self.ativos)]
            for nome, titulo, icone in itens:
                img = Gtk.Image(icon_name=icone)
                img.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)  # ícone decorativo
                caixa = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8, margin_start=6, margin_end=6)
                caixa.append(img)
                caixa.append(Gtk.Label(label=titulo, xalign=0))
                linha = Gtk.ListBoxRow(child=caixa)
                rotular(linha, titulo)
                linha.nome, linha.titulo = nome, titulo
                self.lista.append(linha)
            self.reconstruindo = False
            todas = self.linhas()
            # selecionar fora do bloco reconstruindo para que escolher() troque a página
            self.lista.select_row(next((l for l in todas if l.nome == selecionar), todas[0]))

        def ir(self, nome):
            achada = next((l for l in self.linhas() if l.nome == nome), None)
            if achada is not None:
                self.lista.select_row(achada)

        def ir_item(self, n):
            todas = self.linhas()
            if n <= len(todas):
                self.lista.select_row(todas[n - 1])

        def escolher(self, _lista, linha):
            if self.reconstruindo or linha is None:
                return
            self.atual = linha.nome
            if self.atual not in self.paginas:
                self.paginas[self.atual] = self.criar_pagina(self.atual)
                self.pilha.add_named(self.paginas[self.atual], self.atual)
            self.pilha.set_visible_child_name(self.atual)
            self.conteudo.set_title(linha.titulo)
            try:
                anunciar(self.conteudo, linha.titulo)
            except (AttributeError, TypeError):
                pass  # versão do GTK sem anúncio: segue em silêncio

        def criar_pagina(self, nome):
            m = mods[nome]
            f = faltando(m)
            if f:
                linhas = [_("Falta instalar: {x}").format(x=", ".join(f))] + [c for c in map(como_instalar, f) if c]
                return Adw.StatusPage(title=m.NOME, description="\n".join(linhas),
                                      icon_name="dialog-warning-symbolic")
            try:
                return m.pagina()
            except Exception as e:
                return Adw.StatusPage(title=m.NOME, description=_("Erro ao abrir o módulo: {e}").format(e=e),
                                      icon_name="dialog-error-symbolic")

        def sobre(self):
            campos = dict(application_name="Canivety", application_icon="local.moralzin.Canivety", version=VERSAO,
                          developer_name="moralzin", license_type=Gtk.License.GPL_3_0,
                          website="https://github.com/vinimvarjao/canivety",
                          issue_url="https://github.com/vinimvarjao/canivety/issues",
                          comments=_("Caixa de ferramentas modular para Linux."))
            if hasattr(Adw, "AboutDialog"):
                Adw.AboutDialog(**campos).present(self)
            else:
                Adw.AboutWindow(transient_for=self, **campos).present()

        def atalhos(self):
            if not hasattr(Adw, "ShortcutsDialog"):
                return
            secao = Adw.ShortcutsSection(title=_("Geral"))
            for titulo, atalho in ((_("Sair"), "<Primary>q"), (_("Abrir Módulos"), "<Primary>comma"),
                                   (_("Mostrar atalhos"), "F1"),
                                   (_("Selecionar item da barra lateral, de 1 a 9"), "<Primary>1")):
                secao.add(Adw.ShortcutsItem(title=titulo, accelerator=atalho))
            dialogo = Adw.ShortcutsDialog()
            dialogo.add(secao)
            dialogo.present(self)

        def ao_fechar(self, *args):
            salvar(self.ativos, janela=[self.get_width(), self.get_height()], ultima=self.atual)
            return False  # deixa a janela fechar

    app = Adw.Application(application_id="local.moralzin.Canivety")
    app.connect("activate", lambda a: (a.props.active_window or Janela(a)).present())
    app.run([])


def teste():
    assert interpretar("{") == {}
    assert interpretar("[1]") == {}
    assert interpretar('{"ativos": ["webcam"]}') == {"ativos": ["webcam"]}
    assert ativos_de({"ativos": "x"}) == set()
    assert tamanho_de({"janela": [800, 600]}) == (800, 600)
    assert tamanho_de({"janela": "x"}) == (920, 720)


def main(args):
    if args == ["--versao"]:
        print(VERSAO)
        return
    mods = descobrir()
    if args in (["-h"], ["--help"]):
        print(ajuda(mods))
    elif args == ["--teste"]:
        comum._t = gettext.NullTranslations()  # os asserts comparam com os textos em português
        teste()
        print(_("{n}: ok").format(n="canivety"))
        for nome, m in sorted(mods.items()):
            if hasattr(m, "teste"):
                m.teste()
                print(_("{n}: ok").format(n=nome))
        comum.teste()
        print(_("{n}: ok").format(n="comum"))
    elif args:
        m = mods.get(args[0])
        if m is None:
            print(_("comando desconhecido: {n}. Use --help para ver os módulos.").format(n=args[0]), file=sys.stderr)
            sys.exit(2)
        if not hasattr(m, "cli"):
            print(_("o módulo {n} não tem comandos de terminal").format(n=args[0]), file=sys.stderr)
            sys.exit(2)
        m.cli(args[1:])
    else:
        janela(mods)


if __name__ == "__main__":
    main(sys.argv[1:])
