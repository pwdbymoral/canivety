"""Módulo Bluetooth: apelidos dos aparelhos pareados (propriedade Alias do BlueZ)."""
import sys

NOME = "Bluetooth"
DESCRICAO = "Dá apelidos aos aparelhos pareados. Vale só neste computador."
ICONE = "bluetooth-symbolic"
REQUISITOS = []


def dispositivos(objetos):
    """Saída do GetManagedObjects -> aparelhos pareados, em ordem de nome."""
    achados = []
    for caminho, ifaces in objetos.items():
        d = ifaces.get("org.bluez.Device1")
        if d and d.get("Paired"):
            achados.append({"caminho": caminho, "mac": d["Address"], "nome": d.get("Name", d["Address"]),
                            "alias": d.get("Alias", d["Address"]), "conectado": bool(d.get("Connected"))})
    return sorted(achados, key=lambda a: (a["nome"].lower(), a["mac"]))


def _chamar(caminho, interface, metodo, args, tipo_resposta):
    from gi.repository import Gio, GLib
    barramento = Gio.bus_get_sync(Gio.BusType.SYSTEM)
    return barramento.call_sync("org.bluez", caminho, interface, metodo, args, tipo_resposta, 0, 3000, None)


def listar():
    from gi.repository import GLib
    r = _chamar("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None,
                GLib.VariantType("(a{oa{sa{sv}}})"))
    return dispositivos(r.unpack()[0])


def definir_alias(caminho, texto):
    """Texto vazio devolve o nome original do aparelho (regra do BlueZ)."""
    from gi.repository import GLib
    _chamar(caminho, "org.freedesktop.DBus.Properties", "Set",
            GLib.Variant("(ssv)", ("org.bluez.Device1", "Alias", GLib.Variant("s", texto))), None)


def pagina():
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk

    class Pagina(Adw.PreferencesPage):
        def __init__(self):
            super().__init__()
            self.grupo = None
            self.connect("map", lambda _: self.recarregar())

        def recarregar(self, aviso=""):
            if self.grupo:
                self.remove(self.grupo)
            self.grupo = Adw.PreferencesGroup(
                title="Aparelhos pareados",
                description="O apelido vale só neste computador; o aparelho continua se anunciando com o nome original.")
            try:
                itens = listar()
            except GLib.Error as e:
                itens, aviso = [], f"Bluetooth indisponível: {e.message}"
            if aviso:
                self.grupo.set_description(aviso)
            for d in itens:
                self.grupo.add(self.linha(d))
            self.add(self.grupo)

        def linha(self, d):
            titulo = f"{d['nome']} · {d['mac']}" + (" · conectado" if d["conectado"] else "")
            l = Adw.EntryRow(title=titulo, text=d["alias"], show_apply_button=True)
            l.connect("apply", lambda r: self.gravar(d, r.get_text()))
            volta = Gtk.Button(icon_name="edit-undo-symbolic", valign=Gtk.Align.CENTER,
                               tooltip_text="Voltar ao nome original")
            volta.add_css_class("flat")
            volta.connect("clicked", lambda _: self.gravar(d, ""))
            l.add_suffix(volta)
            return l

        def gravar(self, d, texto):
            try:
                definir_alias(d["caminho"], texto)
                self.recarregar()
            except GLib.Error as e:
                self.recarregar(f"Não consegui renomear: {e.message}")

    return Pagina()


def cli(args):
    from gi.repository import GLib
    try:
        if args[:1] == ["listar"]:
            for d in listar():
                print(f"{d['mac']}  {d['alias']}" + ("" if d["alias"] == d["nome"] else f"  (nome: {d['nome']})"))
        elif args[:1] == ["apelido"] and len(args) == 3:
            achado = [d for d in listar() if d["mac"].upper() == args[1].upper()]
            if not achado:
                sys.exit(f"Aparelho {args[1]} não está pareado.")
            definir_alias(achado[0]["caminho"], args[2])
        else:
            sys.exit('uso: canivety bluetooth listar | apelido MAC "nome" (nome vazio volta ao original)')
    except GLib.Error as e:
        sys.exit(e.message)


def teste():
    obj = {"/org/bluez/hci0/dev_AA": {"org.bluez.Device1": {"Address": "AA", "Name": "Fone", "Alias": "Fone Azul",
                                                              "Paired": True, "Connected": True}},
           "/org/bluez/hci0/dev_BB": {"org.bluez.Device1": {"Address": "BB", "Name": "Novo", "Paired": False}},
           "/org/bluez/hci0": {"org.bluez.Adapter1": {}}}
    assert dispositivos(obj) == [{"caminho": "/org/bluez/hci0/dev_AA", "mac": "AA", "nome": "Fone",
                                  "alias": "Fone Azul", "conectado": True}]
