"""Módulo Volume: libera o volume acima de 100% (até 150%) no GNOME, no KDE e direto no PipeWire."""
import re
import subprocess
import sys

from comum import _, ambiente, anunciar, erro_legivel, rotular, saida

NOME = "Volume"
DESCRICAO = "Libera o volume acima de 100% (até 150%) para vídeos e áudios baixos. Acima de 100% o som pode distorcer."
ICONE = "audio-volume-high-symbolic"
REQUISITOS = ["wpctl"]
CATEGORIA = "avancado"

SAIDA = "@DEFAULT_AUDIO_SINK@"
LIMITE = 150  # %


def ler_volume(texto):
    """'Volume: 0.45 [MUTED]' -> (45, True); None se o texto não for de volume."""
    achado = re.match(r"Volume:\s*([\d.]+)(\s*\[MUTED\])?", texto or "")
    return (round(float(achado.group(1)) * 100), bool(achado.group(2))) if achado else None


def volume_atual():
    return ler_volume(saida(["wpctl", "get-volume", SAIDA]))


def comando_volume(percentual):
    if not 0 <= percentual <= LIMITE:
        raise ValueError(percentual)
    return ["wpctl", "set-volume", SAIDA, f"{percentual / 100:.2f}", "-l", f"{LIMITE / 100:.2f}"]


def comando_liberar(de, ligado):
    """Comando que (des)libera o volume acima de 100% nas teclas e no painel do ambiente; None se não houver."""
    if de == "gnome":
        return ["gsettings", "set", "org.gnome.desktop.sound", "allow-volume-above-100-percent",
                "true" if ligado else "false"]
    if de == "kde":
        return ["kwriteconfig6", "--file", "plasmaparc", "--group", "General", "--key", "RaiseMaximumVolume",
                "--type", "bool", "true" if ligado else "false"]
    return None


def liberado(de):
    if de == "gnome":
        return saida(["gsettings", "get", "org.gnome.desktop.sound", "allow-volume-above-100-percent"]) == "true"
    if de == "kde":
        return saida(["kreadconfig6", "--file", "plasmaparc", "--group", "General", "--key",
                      "RaiseMaximumVolume"]) == "true"
    return False


def executar(argv):
    r = subprocess.run(argv, capture_output=True, text=True, timeout=15)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or argv[0])


def pagina():
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk

    class Pagina(Adw.PreferencesPage):
        def __init__(self):
            super().__init__()
            self.de = ambiente()
            self.espera = 0  # id do adiamento do ajuste (evita rodar o wpctl a cada pixel do arrasto)

            grupo = Adw.PreferencesGroup(title=_("Volume da saída de som atual"))
            self.escala = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, LIMITE, 1)
            self.escala.set_hexpand(True)
            self.escala.set_draw_value(True)
            self.escala.set_value_pos(Gtk.PositionType.RIGHT)
            self.escala.add_mark(100, Gtk.PositionType.BOTTOM, "100%")
            rotular(self.escala, _("Volume em porcentagem"))
            atual = volume_atual()
            self.escala.set_value(atual[0] if atual else 0)
            self.escala.connect("value-changed", self.mudou)
            linha = Adw.ActionRow(title=_("Volume"), subtitle=_("Passe de 100% só se o som estiver baixo."))
            linha.add_suffix(self.escala)
            self.escala.set_size_request(260, -1)
            linha.set_sensitive(atual is not None)
            grupo.add(linha)
            self.add(grupo)

            grupo2 = Adw.PreferencesGroup(title=_("Teclas de volume e painel do sistema"))
            self.chave = Adw.SwitchRow(title=_("Permitir volume acima de 100%"),
                                       subtitle=_("Vale para as teclas de volume e para o controle do painel."))
            rotular(self.chave, _("Permitir volume acima de 100% nas teclas e no painel"))
            if self.de == "outro":
                self.chave.set_sensitive(False)
                self.chave.set_subtitle(_("Este ambiente não é GNOME nem KDE; use o ajuste dele."))
            else:
                self.chave.set_active(liberado(self.de))
                self.chave.connect("notify::active", self.alternou)
            grupo2.add(self.chave)
            self.mensagem = Gtk.Label(wrap=True, xalign=0)
            grupo2.add(self.mensagem)
            self.add(grupo2)

        def aviso(self, msg):
            self.mensagem.set_text(msg)
            anunciar(self, msg)

        def mudou(self, escala):
            if self.espera:
                GLib.source_remove(self.espera)
            self.espera = GLib.timeout_add(200, self.aplicar_volume, int(escala.get_value()))

        def aplicar_volume(self, valor):
            self.espera = 0
            try:
                executar(comando_volume(valor))
            except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                self.aviso(_("Não consegui mudar o volume: {e}").format(e=erro_legivel(e)))
            return False

        def alternou(self, chave, _p):
            ligado = chave.get_active()
            try:
                executar(comando_liberar(self.de, ligado))
                self.aviso(_("Volume acima de 100% liberado.") if ligado else _("Volume limitado a 100% de novo."))
                if not ligado and self.escala.get_value() > 100:
                    self.escala.set_value(100)
            except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                self.aviso(_("Não consegui mudar o ajuste: {e}").format(e=erro_legivel(e)))

    return Pagina()


USO = _("uso: canivety volume estado | definir PORCENTO (0 a 150) | acima100 ligar|desligar")


def _sair(msg, codigo):
    print(msg, file=sys.stderr)
    sys.exit(codigo)


def cli(args):
    if args[:1] in (["-h"], ["--help"]):
        print(USO)
        sys.exit(0)
    de = ambiente()
    try:
        if args == ["estado"]:
            atual = volume_atual()
            print(_("Volume: {v}%{m}").format(v=atual[0], m=_(" (mudo)") if atual[1] else "") if atual
                  else _("Volume indisponível"))
            print(_("Acima de 100% nas teclas e no painel: {s}").format(s=_("sim") if liberado(de) else _("não")))
        elif len(args) == 2 and args[0] == "definir" and args[1].isdigit() and int(args[1]) <= LIMITE:
            executar(comando_volume(int(args[1])))
        elif len(args) == 2 and args[0] == "acima100" and args[1] in ("ligar", "desligar"):
            comando = comando_liberar(de, args[1] == "ligar")
            if not comando:
                _sair(_("Este ambiente não é GNOME nem KDE."), 1)
            executar(comando)
        else:
            _sair(USO, 2)
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        _sair(erro_legivel(e), 1)


def teste():
    assert ler_volume("Volume: 0.45") == (45, False)
    assert ler_volume("Volume: 1.50 [MUTED]") == (150, True)
    assert ler_volume("") is None and ler_volume(None) is None
    assert comando_volume(120) == ["wpctl", "set-volume", SAIDA, "1.20", "-l", "1.50"]
    for ruim in (-1, 151):
        try:
            comando_volume(ruim)
            assert False, ruim
        except ValueError:
            pass
    assert comando_liberar("gnome", True)[-1] == "true" and comando_liberar("kde", False)[-1] == "false"
    assert comando_liberar("outro", True) is None
