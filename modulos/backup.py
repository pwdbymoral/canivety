"""Módulo Backup: guarda e restaura as configurações do desktop (KDE e GNOME) e a lista de apps Flatpak."""
import datetime
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import threading
from pathlib import Path

from comum import _, ambiente, anunciar, erro_legivel, rotular, saida

NOME = "Backup"
DESCRICAO = "Guarda as configurações do seu desktop e a lista de apps Flatpak em um arquivo, e restaura depois."
ICONE = "document-save-symbolic"
REQUISITOS = []

# Só ajustes: nada de senhas, carteira (kwallet), históricos ou arquivos pessoais.
ARQUIVOS_KDE = [
    "kdeglobals", "kwinrc", "kglobalshortcutsrc", "plasma-org.kde.plasma.desktop-appletsrc", "plasmashellrc",
    "kcminputrc", "kxkbrc", "powerdevilrc", "plasmaparc", "dolphinrc", "konsolerc", "kscreenlockerrc",
    "ksmserverrc", "breezerc", "klipperrc", "krunnerrc", "baloofilerc", "spectaclerc", "plasma-localerc",
    "plasmanotifyrc", "kaccessrc", "kiorc", "katerc", "gwenviewrc", "systemmonitorrc", "arkrc", "okularrc",
]
SECOES_DCONF = ("org/gnome/desktop/", "org/gnome/shell/", "org/gnome/settings-daemon/", "org/gnome/mutter/",
                "org/gnome/nautilus/", "org/gnome/terminal/", "org/gnome/system/", "org/gnome/gnome-session/")
LIMITE_ARQUIVO = 5 * 1024 * 1024  # bytes; ajustes de verdade são bem menores
VERSAO_FORMATO = 1
PASTA_PADRAO = Path.home() / "Backups"
ID_FLATPAK = re.compile(r"^[A-Za-z0-9_.-]+$")


# ---------- coletar ----------

def filtrar_dconf(texto):
    """Mantém só as seções [caminho] permitidas de um `dconf dump /`."""
    saida_, mantem = [], False
    for linha in texto.splitlines():
        if linha.startswith("["):
            mantem = (linha[1:].split("]")[0] + "/").startswith(SECOES_DCONF)  # "+/": [org/gnome/shell] também vale
        if mantem:
            saida_.append(linha)
    return "\n".join(saida_).strip() + "\n" if saida_ else ""


def flatpaks_instalados():
    """Linhas 'instalacao origem app' dos apps Flatpak instalados."""
    texto = saida(["flatpak", "list", "--app", "--columns=installation,origin,application"]) or ""
    return [" ".join(l.split()) for l in texto.splitlines() if len(l.split()) == 3]


def arquivos_kde(casa):
    pasta = Path(casa) / ".config"
    return [n for n in ARQUIVOS_KDE if (pasta / n).is_file() and (pasta / n).stat().st_size <= LIMITE_ARQUIVO]


def coletar(casa, dconf, flatpaks, de):
    """Tudo o que entra no backup, como {nome no arquivo: bytes}. Vazio se não houver nada."""
    itens = {}
    for n in arquivos_kde(casa):
        itens[f"kde/{n}"] = (Path(casa) / ".config" / n).read_bytes()
    if dconf:
        itens["dconf.ini"] = dconf.encode()
    if flatpaks:
        itens["flatpaks.txt"] = ("\n".join(flatpaks) + "\n").encode()
    if itens:
        manifesto = {"app": "canivety", "formato": VERSAO_FORMATO, "ambiente": de,
                     "criado": datetime.datetime.now().isoformat(timespec="seconds")}
        itens["manifest.json"] = json.dumps(manifesto).encode()
    return itens


def empacotar(destino, itens):
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(destino, "w:gz") as tar:
        for nome, dados in itens.items():
            info = tarfile.TarInfo(nome)
            info.size, info.mode = len(dados), 0o600
            tar.addfile(info, io.BytesIO(dados))
    os.chmod(destino, 0o600)  # pode ter atalhos e preferências pessoais


def criar(destino, desktop=True, flatpak=True, casa=None):
    """Cria o backup em `destino`; devolve a lista de nomes guardados."""
    de = ambiente()
    dconf = filtrar_dconf(saida(["dconf", "dump", "/"]) or "") if desktop else ""
    itens = coletar(casa or Path.home(), dconf, flatpaks_instalados() if flatpak else [], de)
    if desktop is False:
        itens = {n: d for n, d in itens.items() if not n.startswith("kde/") and n != "dconf.ini"}
    if set(itens) <= {"manifest.json"}:
        raise RuntimeError(_("Não encontrei nada para guardar."))
    empacotar(destino, itens)
    return sorted(n for n in itens if n != "manifest.json")


# ---------- ler e conferir (o arquivo pode ter vindo de qualquer lugar: nada é executado nem extraído) ----------

def nome_valido(nome):
    return nome in ("manifest.json", "dconf.ini", "flatpaks.txt") or \
        (nome.startswith("kde/") and nome[4:] in ARQUIVOS_KDE)


def linha_flatpak_valida(linha):
    partes = linha.split()
    return len(partes) == 3 and partes[0] in ("user", "system") and all(ID_FLATPAK.match(p) for p in partes[1:])


def ler(arquivo):
    """Conteúdo do backup: {'manifest': dict, 'kde': {nome: bytes}, 'dconf': str, 'flatpaks': [linhas]}."""
    dados = {"manifest": {}, "kde": {}, "dconf": "", "flatpaks": []}
    try:
        with tarfile.open(arquivo, "r:gz") as tar:
            for m in tar.getmembers():
                if not (m.isfile() and nome_valido(m.name) and m.size <= LIMITE_ARQUIVO):
                    continue  # ignora qualquer coisa fora do formato (links, caminhos estranhos, arquivos enormes)
                bruto = tar.extractfile(m).read()
                if m.name == "manifest.json":
                    manifesto = json.loads(bruto)
                    dados["manifest"] = manifesto if isinstance(manifesto, dict) else {}
                elif m.name == "dconf.ini":
                    dados["dconf"] = filtrar_dconf(bruto.decode("utf-8", "replace"))
                elif m.name == "flatpaks.txt":
                    dados["flatpaks"] = [l.strip() for l in bruto.decode("utf-8", "replace").splitlines()
                                         if linha_flatpak_valida(l.strip())]
                else:
                    dados["kde"][m.name[4:]] = bruto
    except (tarfile.TarError, OSError, ValueError, EOFError) as e:
        raise RuntimeError(_("Este arquivo não parece um backup do Canivety ({e}).").format(e=e)) from e
    if dados["manifest"].get("app") != "canivety" or not (dados["kde"] or dados["dconf"] or dados["flatpaks"]):
        raise RuntimeError(_("Este arquivo não parece um backup do Canivety."))
    return dados


def resumo(dados):
    """Linhas curtas do que o backup contém."""
    linhas = []
    if dados["kde"]:
        linhas.append(_("Arquivos de configuração do KDE: {n}").format(n=len(dados["kde"])))
    if dados["dconf"]:
        linhas.append(_("Configurações do GNOME"))
    if dados["flatpaks"]:
        linhas.append(_("Apps Flatpak: {n}").format(n=len(dados["flatpaks"])))
    return linhas


# ---------- restaurar ----------

def restaurar(dados, desktop=True, flatpak=True, casa=None, instalar=None):
    """Aplica o backup. Devolve as linhas do relatório. `instalar(linha)` existe para teste."""
    casa = Path(casa or Path.home())
    relatorio = []
    if desktop and dados["kde"]:
        pasta = casa / ".config"
        pasta.mkdir(parents=True, exist_ok=True)
        for nome, bruto in dados["kde"].items():
            tmp = pasta / f".{nome}.canivety"
            tmp.write_bytes(bruto)
            os.replace(tmp, pasta / nome)  # troca inteira: nunca deixa o arquivo pela metade
        relatorio.append(_("Arquivos do KDE restaurados: {n}.").format(n=len(dados["kde"])))
    if desktop and dados["dconf"]:
        r = subprocess.run(["dconf", "load", "/"], input=dados["dconf"], capture_output=True, text=True, timeout=60)
        relatorio.append(_("Configurações do GNOME restauradas.") if r.returncode == 0 else
                         _("Não consegui restaurar as configurações do GNOME: {e}").format(e=r.stderr.strip()))
    if flatpak and dados["flatpaks"]:
        ja = set(flatpaks_instalados()) if instalar is None else set()
        instalar = instalar or instalar_flatpak
        for linha in dados["flatpaks"]:
            if linha in ja:
                continue
            erro = instalar(linha)
            relatorio.append((_("Instalado: {a}") if not erro else _("Não instalei {a}: {e}"))
                             .format(a=linha.split()[2], e=erro))
    return relatorio


def instalar_flatpak(linha):
    inst, origem, app = linha.split()
    r = subprocess.run(["flatpak", "install", f"--{inst}", "-y", "--noninteractive", origem, app],
                       capture_output=True, text=True, timeout=1800)
    return "" if r.returncode == 0 else (r.stderr.strip().splitlines() or ["flatpak"])[-1]


def caminho_padrao(prefixo="canivety"):
    return PASTA_PADRAO / f"{prefixo}-{datetime.date.today().isoformat()}.tar.gz"


def copia_de_seguranca():
    """Guarda o estado de hoje antes de restaurar por cima. Devolve o caminho (None se não havia nada)."""
    destino = PASTA_PADRAO / f"canivety-antes-de-restaurar-{datetime.datetime.now():%Y-%m-%d-%H%M%S}.tar.gz"
    try:
        criar(destino, flatpak=False)
    except RuntimeError:
        return None
    return destino


def pagina():
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gio, GLib, Gtk

    class Pagina(Adw.PreferencesPage):
        def __init__(self):
            super().__init__()
            self.dados = None
            self.arquivo = None
            n_kde = len(arquivos_kde(Path.home()))
            grupo = Adw.PreferencesGroup(title=_("Criar backup"),
                                         description=_("Não entram senhas, carteira de senhas nem seus arquivos."))
            self.sw_desktop = Adw.SwitchRow(title=_("Configurações do desktop"), active=True,
                                            subtitle=_("Arquivos do KDE encontrados: {n}; mais as configurações do GNOME, se existirem")
                                            .format(n=n_kde))
            self.sw_flatpak = Adw.SwitchRow(title=_("Lista de apps Flatpak"), active=True,
                                            subtitle=_("Só os nomes; os apps são baixados de novo ao restaurar"))
            rotular(self.sw_desktop, _("Incluir configurações do desktop no backup"))
            rotular(self.sw_flatpak, _("Incluir a lista de apps Flatpak no backup"))
            botao = Gtk.Button(label=_("Criar backup…"), halign=Gtk.Align.END, css_classes=["suggested-action", "pill"])
            botao.connect("clicked", lambda _b: self.escolher(salvar=True))
            for w in (self.sw_desktop, self.sw_flatpak, botao):
                grupo.add(w)
            self.add(grupo)

            self.grupo_restaurar = Adw.PreferencesGroup(
                title=_("Restaurar backup"),
                description=_("Antes de restaurar, o Canivety guarda uma cópia do que existe hoje."))
            abrir = Gtk.Button(label=_("Escolher um backup…"), halign=Gtk.Align.END)
            abrir.connect("clicked", lambda _b: self.escolher(salvar=False))
            self.grupo_restaurar.add(abrir)
            self.add(self.grupo_restaurar)

            self.grupo_conteudo = None
            self.mensagem = Gtk.Label(wrap=True, xalign=0, selectable=True)
            self.spinner = Gtk.Spinner()
            rodape = Adw.PreferencesGroup()
            rodape.add(self.mensagem)
            rodape.add(self.spinner)
            self.add(rodape)

        def aviso(self, msg):
            self.mensagem.set_text(msg)
            anunciar(self, msg)

        def escolher(self, salvar):
            dialogo = Gtk.FileDialog()
            filtro = Gtk.FileFilter(name=_("Backups do Canivety (*.tar.gz)"))
            filtro.add_pattern("*.tar.gz")
            dialogo.set_default_filter(filtro)
            PASTA_PADRAO.mkdir(parents=True, exist_ok=True)
            dialogo.set_initial_folder(Gio.File.new_for_path(str(PASTA_PADRAO)))
            if salvar:
                dialogo.set_initial_name(caminho_padrao().name)
                dialogo.save(self.get_root(), None, self.salvou, dialogo)
            else:
                dialogo.open(self.get_root(), None, self.abriu, dialogo)

        def salvou(self, _origem, resultado, dialogo):
            try:
                destino = dialogo.save_finish(resultado).get_path()
            except GLib.Error:
                return  # cancelou
            try:
                nomes = criar(destino, self.sw_desktop.get_active(), self.sw_flatpak.get_active())
                self.aviso(_("Backup criado em {d} ({n} itens).").format(d=destino, n=len(nomes)))
            except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                self.aviso(_("Não consegui criar o backup: {e}").format(e=erro_legivel(e)))

        def abriu(self, _origem, resultado, dialogo):
            try:
                arquivo = dialogo.open_finish(resultado).get_path()
            except GLib.Error:
                return
            try:
                self.dados = ler(arquivo)
            except RuntimeError as e:
                self.aviso(str(e))
                return
            self.arquivo = arquivo
            self.mostrar_conteudo()

        def mostrar_conteudo(self):
            if self.grupo_conteudo:
                self.remove(self.grupo_conteudo)
            criado = self.dados["manifest"].get("criado", "?")
            de = self.dados["manifest"].get("ambiente", "?")
            self.grupo_conteudo = Adw.PreferencesGroup(
                title=_("Conteúdo do backup"),
                description=_("Criado em {c}, no ambiente {a}.").format(c=criado, a=de))
            self.sw_rest_desktop = Adw.SwitchRow(title=_("Restaurar configurações do desktop"),
                                                 active=bool(self.dados["kde"] or self.dados["dconf"]),
                                                 sensitive=bool(self.dados["kde"] or self.dados["dconf"]),
                                                 subtitle=", ".join(resumo({**self.dados, "flatpaks": []})) or
                                                 _("Não há configurações neste backup"))
            self.sw_rest_flatpak = Adw.SwitchRow(title=_("Instalar os apps Flatpak que faltam"),
                                                 active=bool(self.dados["flatpaks"]),
                                                 sensitive=bool(self.dados["flatpaks"]),
                                                 subtitle=_("Apps Flatpak: {n}").format(n=len(self.dados["flatpaks"])))
            botao = Gtk.Button(label=_("Restaurar…"), halign=Gtk.Align.END, css_classes=["destructive-action", "pill"])
            botao.connect("clicked", lambda _b: self.confirmar())
            for w in (self.sw_rest_desktop, self.sw_rest_flatpak, botao):
                self.grupo_conteudo.add(w)
            self.add(self.grupo_conteudo)

        def confirmar(self):
            dialogo = Adw.AlertDialog(
                heading=_("Restaurar este backup?"),
                body=_("Seus ajustes atuais serão substituídos. Antes, uma cópia deles vai para {p}. "
                       "Saia da sessão e entre de novo para tudo valer.").format(p=PASTA_PADRAO))
            dialogo.add_response("cancelar", _("Cancelar"))
            dialogo.add_response("restaurar", _("Restaurar"))
            dialogo.set_response_appearance("restaurar", Adw.ResponseAppearance.DESTRUCTIVE)
            dialogo.connect("response", lambda _d, r: self.restaurar() if r == "restaurar" else None)
            dialogo.present(self.get_root())

        def restaurar(self):
            desktop, flatpak = self.sw_rest_desktop.get_active(), self.sw_rest_flatpak.get_active()
            self.spinner.start()
            self.aviso(_("Restaurando…"))

            def trabalho():
                try:
                    seguranca = copia_de_seguranca() if desktop else None
                    linhas = restaurar(self.dados, desktop, flatpak)
                    if seguranca:
                        linhas.append(_("Cópia do estado anterior: {p}").format(p=seguranca))
                    msg = "\n".join(linhas) or _("Nada a restaurar.")
                except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                    msg = _("Não consegui restaurar: {e}").format(e=erro_legivel(e))
                GLib.idle_add(self.terminou, msg)

            threading.Thread(target=trabalho, daemon=True).start()

        def terminou(self, msg):
            self.spinner.stop()
            self.aviso(msg)
            return False

    return Pagina()


USO = _("uso: canivety backup criar [ARQUIVO] [--sem-desktop] [--sem-flatpak]\n"
        "            | ver ARQUIVO | restaurar ARQUIVO [--sem-desktop] [--sem-flatpak]")


def _sair(msg, codigo):
    print(msg, file=sys.stderr)
    sys.exit(codigo)


def cli(args):
    if args[:1] in (["-h"], ["--help"]):
        print(USO)
        sys.exit(0)
    desktop, flatpak = "--sem-desktop" not in args, "--sem-flatpak" not in args
    resto = [a for a in args[1:] if not a.startswith("--")]
    cmd = args[0] if args else ""
    if any(a.startswith("--") and a not in ("--sem-desktop", "--sem-flatpak") for a in args):
        _sair(USO, 2)  # flag desconhecida: melhor recusar do que restaurar tudo por engano
    try:
        if cmd == "criar" and len(resto) <= 1:
            destino = Path(resto[0]) if resto else caminho_padrao()
            nomes = criar(destino, desktop, flatpak)
            print(_("Backup criado em {d} ({n} itens).").format(d=destino, n=len(nomes)))
        elif cmd == "ver" and len(resto) == 1:
            print("\n".join(resumo(ler(resto[0]))))
        elif cmd == "restaurar" and len(resto) == 1:
            dados = ler(resto[0])
            seguranca = copia_de_seguranca() if desktop else None
            if seguranca:
                print(_("Cópia do estado anterior: {p}").format(p=seguranca))
            print("\n".join(restaurar(dados, desktop, flatpak)))
        else:
            _sair(USO, 2)
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        _sair(erro_legivel(e), 1)


def teste():
    import tempfile
    dump = "[org/gnome/desktop/interface]\ncolor-scheme='prefer-dark'\n\n[org/gnome/online-accounts]\nx=1\n\n" \
           "[org/gnome/shell]\nfavorite-apps=['a.desktop']\n"
    filtrado = filtrar_dconf(dump)
    assert "prefer-dark" in filtrado and "favorite-apps" in filtrado and "online-accounts" not in filtrado
    assert filtrar_dconf("[org/gnome/online-accounts]\nx=1\n") == ""
    assert linha_flatpak_valida("user flathub org.gnome.Foo") and not linha_flatpak_valida("user flathub x;rm -rf")
    assert not linha_flatpak_valida("user flathub") and not linha_flatpak_valida("other flathub a.b")
    assert nome_valido("kde/kwinrc") and not nome_valido("kde/../../.bashrc") and not nome_valido("kde/kwalletrc")
    with tempfile.TemporaryDirectory() as t:
        casa = Path(t) / "casa"
        (casa / ".config").mkdir(parents=True)
        (casa / ".config" / "kwinrc").write_text("[Windows]\nx=1\n")
        (casa / ".config" / "kwalletrc").write_text("segredo")  # fora da lista: nunca entra
        itens = coletar(casa, filtrado, ["user flathub org.gnome.Foo"], "kde")
        assert sorted(itens) == ["dconf.ini", "flatpaks.txt", "kde/kwinrc", "manifest.json"]
        arq = Path(t) / "b.tar.gz"
        empacotar(arq, itens)
        dados = ler(arq)
        assert dados["kde"] == {"kwinrc": b"[Windows]\nx=1\n"} and dados["flatpaks"] == ["user flathub org.gnome.Foo"]
        assert resumo(dados) == ["Arquivos de configuração do KDE: 1", "Configurações do GNOME", "Apps Flatpak: 1"]
        novo = Path(t) / "novo"
        pedidos = []
        relatorio = restaurar({**dados, "dconf": ""}, casa=novo, instalar=lambda l: pedidos.append(l) or "")
        assert (novo / ".config" / "kwinrc").read_bytes() == b"[Windows]\nx=1\n" and len(pedidos) == 1 and relatorio
        assert not list((novo / ".config").glob(".*.canivety"))
        assert restaurar(dados, desktop=False, flatpak=False, casa=novo) == []
        # arquivo malicioso: caminhos fora do formato, link e backup sem manifesto são ignorados ou recusados
        ruim = Path(t) / "ruim.tar.gz"
        with tarfile.open(ruim, "w:gz") as tar:
            for nome, tipo in (("kde/../../x", tarfile.REGTYPE), ("/etc/passwd", tarfile.REGTYPE),
                               ("kde/kwinrc", tarfile.SYMTYPE), ("manifest.json", tarfile.REGTYPE),
                               ("kde/kdeglobals", tarfile.REGTYPE)):
                info = tarfile.TarInfo(nome)
                info.type = tipo
                dados_ = b'{"app": "canivety"}' if nome == "manifest.json" else b"ok"
                if tipo == tarfile.SYMTYPE:
                    info.linkname = "/etc/shadow"
                    tar.addfile(info)
                else:
                    info.size = len(dados_)
                    tar.addfile(info, io.BytesIO(dados_))
        assert list(ler(ruim)["kde"]) == ["kdeglobals"]
        sem_manifesto = Path(t) / "sem.tar.gz"
        empacotar(sem_manifesto, {"kde/kwinrc": b"x"})
        for invalido in (sem_manifesto, Path(t) / "nao-existe", casa / ".config" / "kwinrc"):
            try:
                ler(invalido)
                assert False, invalido
            except RuntimeError:
                pass
        try:
            criar(Path(t) / "vazio.tar.gz", desktop=False, flatpak=False, casa=casa)
            assert False
        except RuntimeError:
            pass
