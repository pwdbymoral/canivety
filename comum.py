"""Ajudantes compartilhados pelo shell e pelos módulos. Não importa GTK no topo (a CLI roda sem janela).

Textos da interface: msgids em português, traduzidos por gettext (pasta locale/). Use `_("texto")`.
"""
import gettext
import os
import shutil
import subprocess

AQUI = os.path.dirname(os.path.abspath(__file__))
_t = gettext.translation("canivety", os.path.join(AQUI, "locale"), fallback=True)


def _(texto):
    return _t.gettext(texto)  # consulta _t a cada chamada: o autoteste troca o catálogo

# binário -> pacote por família de distribuição (chave = gerenciador)
PACOTES = {
    "adb": {"dnf": "android-tools", "apt": "adb", "pacman": "android-tools", "zypper": "android-tools"},
    "gjs": {"dnf": "gjs", "apt": "gjs", "pacman": "gjs", "zypper": "gjs"},
    "ffmpeg": {"dnf": "ffmpeg-free", "apt": "ffmpeg", "pacman": "ffmpeg", "zypper": "ffmpeg"},
}
_INSTALADOR = {"dnf": "sudo dnf install", "apt": "sudo apt install", "pacman": "sudo pacman -S",
               "zypper": "sudo zypper install"}
_FAMILIA = {"fedora": "dnf", "rhel": "dnf", "centos": "dnf", "nobara": "dnf", "debian": "apt", "ubuntu": "apt",
            "arch": "pacman", "manjaro": "pacman", "suse": "zypper", "opensuse": "zypper"}


def gerenciador(os_release="/etc/os-release"):
    """'dnf' | 'apt' | 'pacman' | 'zypper' | None, lendo ID e ID_LIKE."""
    try:
        with open(os_release, encoding="utf-8") as f:
            dados = dict(l.strip().split("=", 1) for l in f if "=" in l and not l.startswith("#"))
    except OSError:
        return None
    ids = (dados.get("ID", "") + " " + dados.get("ID_LIKE", "")).replace('"', "").lower().split()
    return next((_FAMILIA[i] for i in ids if i in _FAMILIA), None)


def como_instalar(binario, os_release="/etc/os-release"):
    """Comando para instalar o programa nesta distribuição, ou None se não souber."""
    g = gerenciador(os_release)
    pacote = PACOTES.get(binario, {}).get(g)
    return f"{_INSTALADOR[g]} {pacote}" if pacote else None


def ambiente(xdg=None):
    """'kde', 'gnome' ou 'outro', pela variável XDG_CURRENT_DESKTOP."""
    partes = (os.environ.get("XDG_CURRENT_DESKTOP", "") if xdg is None else xdg).upper().split(":")
    return "kde" if "KDE" in partes else "gnome" if "GNOME" in partes else "outro"


NO_FLATPAK = os.path.exists("/.flatpak-info")  # dentro do sandbox, os programas do sistema só existem no host
_achados = set()


def no_host(argv):
    """O comando como deve ser executado: em Flatpak, por `flatpak-spawn --host`."""
    return ["flatpak-spawn", "--host", *argv] if NO_FLATPAK else list(argv)


def existe(binario):
    """O programa existe? Em Flatpak a pergunta vai ao host (só guarda os achados: instalar depois vale na hora)."""
    if not NO_FLATPAK:
        return shutil.which(binario) is not None
    if binario not in _achados:
        r = subprocess.run(no_host(["sh", "-c", 'command -v "$1"', "sh", binario]), capture_output=True, timeout=15)
        if r.returncode:
            return False
        _achados.add(binario)
    return True


def rodar(argv, **kw):
    """subprocess.run que enxerga o sistema inteiro, mesmo em Flatpak. Programa ausente = FileNotFoundError."""
    if NO_FLATPAK and not existe(argv[0]):
        raise FileNotFoundError(argv[0])  # flatpak-spawn devolveria só um código de saída
    return subprocess.run(no_host(argv), **kw)


def iniciar(argv, **kw):
    """subprocess.Popen, com a mesma regra de rodar()."""
    if NO_FLATPAK and not existe(argv[0]):
        raise FileNotFoundError(argv[0])
    return subprocess.Popen(no_host(argv), **kw)


def saida(argv):
    """Texto que o comando imprime, ou None se ele falhou ou não existe."""
    try:
        r = rodar(argv, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def erro_legivel(mensagem):
    """Tira o jargão de erros do D-Bus/GLib: 'GDBus.Error:org.bluez.Error.Failed: Falha' -> 'Falha'."""
    texto = str(mensagem)
    if texto.startswith("GDBus.Error:"):
        texto = texto.split(":", 2)[-1]
    return texto.strip() or str(mensagem)


def rotular(widget, texto):
    """Nome acessível explícito (leitor de tela), em vez de depender do tooltip."""
    from gi.repository import Gtk
    widget.update_property([Gtk.AccessibleProperty.LABEL], [texto])


def anunciar(widget, texto):
    """Faz o leitor de tela falar o texto (mudança de estado que não recebe foco)."""
    from gi.repository import Gtk
    widget.announce(texto, Gtk.AccessibleAnnouncementPriority.MEDIUM)


def vazio(titulo, descricao, icone="dialog-information-symbolic"):
    """Página de estado vazio/erro."""
    from gi.repository import Adw
    return Adw.StatusPage(title=titulo, description=descricao, icon_name=icone)


def teste():
    import tempfile
    def so(texto):
        with tempfile.NamedTemporaryFile("w", suffix=".os", delete=False) as f:
            f.write(texto)
        return f.name
    assert gerenciador(so('ID=nobara\nID_LIKE="rhel centos fedora"\n')) == "dnf"
    assert gerenciador(so("ID=ubuntu\nID_LIKE=debian\n")) == "apt"
    assert gerenciador("/nao/existe") is None
    assert como_instalar("adb", so("ID=arch\n")) == "sudo pacman -S android-tools"
    assert como_instalar("coisa", so("ID=arch\n")) is None
    assert erro_legivel("GDBus.Error:org.bluez.Error.Failed: Não deu") == "Não deu"
    assert erro_legivel("simples") == "simples"
    global NO_FLATPAK
    antes = NO_FLATPAK
    try:
        NO_FLATPAK = False
        assert no_host(["a", "b"]) == ["a", "b"] and existe("sh") and not existe("programa-que-nao-existe-xyz")
        NO_FLATPAK = True
        assert no_host(["a", "b"]) == ["flatpak-spawn", "--host", "a", "b"]
        _achados.add("a")  # finge que o host tem o programa "a"
        try:
            rodar(["programa-que-nao-existe-xyz"])
            assert False
        except FileNotFoundError:
            pass
    finally:
        NO_FLATPAK = antes
        _achados.discard("a")
    assert ambiente("KDE") == "kde" and ambiente("ubuntu:GNOME") == "gnome" and ambiente("XFCE") == "outro"
    assert saida(["true"]) == "" and saida(["false"]) is None and saida(["comando-que-nao-existe"]) is None
