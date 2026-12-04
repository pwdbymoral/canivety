"""Módulo Bluetooth: apelidos e conexão dos aparelhos pareados (propriedades e métodos do BlueZ)."""
import json
import sys
import threading

from comum import _, anunciar, erro_legivel, rotular, vazio

NOME = "Bluetooth"
DESCRICAO = "Dá apelidos aos aparelhos pareados e conecta ou desconecta. Vale só neste computador."
ICONE = "bluetooth-symbolic"
REQUISITOS = []

TEMPO_CONEXAO = 30000  # ms; conectar a um aparelho pode levar vários segundos


def dispositivos(objetos):
    """Saída do GetManagedObjects -> aparelhos pareados, em ordem de nome."""
    achados = []
    for caminho, ifaces in objetos.items():
        d = ifaces.get("org.bluez.Device1")
        if d and d.get("Paired"):
            achados.append({"caminho": caminho, "mac": d["Address"], "nome": d.get("Name", d["Address"]),
                            "alias": d.get("Alias", d["Address"]), "conectado": bool(d.get("Connected"))})
    return sorted(achados, key=lambda a: (a["nome"].lower(), a["mac"]))


def classificar(objetos):
    """Estado a partir do GetManagedObjects: sem_servico (None), sem_adaptador, desligado, vazio ou ok."""
    if objetos is None:
        return "sem_servico"
    adaptadores = [i["org.bluez.Adapter1"] for i in objetos.values() if "org.bluez.Adapter1" in i]
    if not adaptadores:
        return "sem_adaptador"
    if not any(a.get("Powered") for a in adaptadores):
        return "desligado"
    return "ok" if dispositivos(objetos) else "vazio"


def caminho_adaptador(objetos):
    return next((c for c, i in objetos.items() if "org.bluez.Adapter1" in i), None)


def _chamar(caminho, interface, metodo, args, tipo_resposta, tempo=3000):
    from gi.repository import Gio
    barramento = Gio.bus_get_sync(Gio.BusType.SYSTEM)
    return barramento.call_sync("org.bluez", caminho, interface, metodo, args, tipo_resposta, 0, tempo, None)


def objetos():
    from gi.repository import GLib
    r = _chamar("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None,
                GLib.VariantType("(a{oa{sa{sv}}})"))
    return r.unpack()[0]


def listar():
    return dispositivos(objetos())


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

    class Pagina(Gtk.Stack):
        def __init__(self):
            super().__init__()
            self.lista = Adw.PreferencesPage()
            self.grupo = None
            self.add_named(self.lista, "lista")
            self.connect("map", lambda _w: self.recarregar())

        def recarregar(self, aviso=""):
            try:
                dados = objetos()
            except GLib.Error:
                dados = None
            estado = classificar(dados)
            if estado == "ok":
                self.mostrar_lista(dados, aviso)
            else:
                self.mostrar_estado(estado, aviso, caminho_adaptador(dados) if dados else None)

        def mostrar_lista(self, dados, aviso):
            if self.grupo:
                self.lista.remove(self.grupo)
            self.grupo = Adw.PreferencesGroup(title=_("Aparelhos pareados"))
            aviso_fixo = _("O apelido vale só neste computador; o aparelho continua se anunciando com o nome original.")
            self.grupo.set_description(aviso_fixo + ("\n\n" + aviso if aviso else ""))
            for d in dispositivos(dados):
                self.grupo.add(self.linha(d))
            self.lista.add(self.grupo)
            self.set_visible_child_name("lista")

        def mostrar_estado(self, estado, aviso, adaptador):
            textos = {
                "sem_servico": (_("Bluetooth indisponível"),
                                _("O serviço Bluetooth do sistema não respondeu. Confira se o Bluetooth está instalado e ativo."),
                                "bluetooth-disabled-symbolic"),
                "sem_adaptador": (_("Bluetooth indisponível"),
                                  _("Nenhum adaptador Bluetooth foi encontrado neste computador."),
                                  "bluetooth-disabled-symbolic"),
                "desligado": (_("Bluetooth desligado"),
                              _("Ligue o adaptador para ver e conectar os aparelhos."),
                              "bluetooth-disabled-symbolic"),
                "vazio": (_("Nenhum aparelho pareado"),
                          _("Pareie nas configurações do sistema e volte aqui."),
                          "bluetooth-symbolic"),
            }
            titulo, descricao, icone = textos[estado]
            antiga = self.get_child_by_name("estado")
            if antiga:
                self.remove(antiga)
            pagina_estado = vazio(titulo, descricao + ("\n" + aviso if aviso else ""), icone)
            if estado == "desligado":
                botao = Gtk.Button(label=_("Ligar Bluetooth"), halign=Gtk.Align.CENTER,
                                   css_classes=["pill", "suggested-action"])
                botao.connect("clicked", lambda _b: self.ligar(adaptador))
                pagina_estado.set_child(botao)
            self.add_named(pagina_estado, "estado")
            self.set_visible_child_name("estado")

        def ligar(self, adaptador):
            try:
                _chamar(adaptador, "org.freedesktop.DBus.Properties", "Set",
                        GLib.Variant("(ssv)", ("org.bluez.Adapter1", "Powered", GLib.Variant("b", True))), None)
                msg = _("Bluetooth ligado.")
            except GLib.Error as e:
                msg = _("Não consegui ligar o Bluetooth: {e}").format(e=erro_legivel(e.message))
            self.recarregar(msg)
            anunciar(self, msg)

        def linha(self, d):
            estado = _("conectado") if d["conectado"] else _("desconectado")
            linha = Adw.ActionRow(title=d["alias"], subtitle=f"{d['nome']} · {d['mac']} · {estado}")

            def renomear(entrada):
                if entrada.get_text().strip():
                    self.gravar(d, entrada.get_text().strip())

            entrada = Gtk.Entry(placeholder_text=_("Novo apelido"), valign=Gtk.Align.CENTER, width_chars=14)
            rotular(entrada, _("Novo apelido de {n}").format(n=d["nome"]))
            entrada.connect("activate", renomear)

            spinner = Gtk.Spinner()
            if d["conectado"]:
                botao = Gtk.Button(label=_("Desconectar"), valign=Gtk.Align.CENTER)
                rotular(botao, _("Desconectar de {n}").format(n=d["nome"]))
            else:
                botao = Gtk.Button(label=_("Conectar"), valign=Gtk.Align.CENTER)
                rotular(botao, _("Conectar a {n}").format(n=d["nome"]))
            botao.connect("clicked", lambda b: self.alternar(d, b, spinner))

            volta = Gtk.Button(icon_name="edit-undo-symbolic", valign=Gtk.Align.CENTER,
                               tooltip_text=_("Voltar ao nome original"))
            volta.set_size_request(40, 40)
            volta.add_css_class("flat")
            rotular(volta, _("Voltar ao nome original de {n}").format(n=d["nome"]))
            volta.connect("clicked", lambda _b: self.gravar(d, ""))

            for w in (entrada, spinner, botao, volta):
                linha.add_suffix(w)
            return linha

        def alternar(self, d, botao, spinner):
            ligar = not d["conectado"]
            botao.set_sensitive(False)
            spinner.start()

            def trabalho():
                try:
                    _chamar(d["caminho"], "org.bluez.Device1", "Connect" if ligar else "Disconnect", None, None,
                            TEMPO_CONEXAO)
                    msg = (_("Conectado a {n}") if ligar else _("Desconectado de {n}")).format(n=d["nome"])
                except GLib.Error as e:
                    msg = (_("Não consegui conectar a {n}: {e}") if ligar
                           else _("Não consegui desconectar de {n}: {e}")).format(n=d["nome"],
                                                                                 e=erro_legivel(e.message))
                GLib.idle_add(self.terminou, msg)

            threading.Thread(target=trabalho, daemon=True).start()

        def terminou(self, msg):
            self.recarregar(msg)
            anunciar(self, msg)
            return False

        def gravar(self, d, texto):
            try:
                definir_alias(d["caminho"], texto)
                msg = (_("Apelido de {n} salvo.") if texto else _("{n} voltou ao nome original.")).format(n=d["nome"])
            except GLib.Error as e:
                msg = _("Não consegui renomear {n}: {e}").format(n=d["nome"], e=erro_legivel(e.message))
            self.recarregar(msg)
            anunciar(self, msg)

    return Pagina()


USO = _("uso: canivety bluetooth listar [--json] | apelido MAC \"nome\" | conectar MAC | desconectar MAC\n"
        "  (nome vazio volta ao nome original)")


def _sair(msg, codigo):
    print(msg, file=sys.stderr)
    sys.exit(codigo)


def _achar(mac):
    for d in listar():
        if d["mac"].upper() == mac.upper():
            return d
    _sair(_("Aparelho {m} não está pareado.").format(m=mac), 1)


def cli(args):
    from gi.repository import GLib
    if args[:1] in (["-h"], ["--help"]):
        print(USO)
        sys.exit(0)
    cmd, resto = (args[0], args[1:]) if args else ("", [])
    try:
        if cmd in ("listar", "list") and resto in ([], ["--json"]):
            itens = listar()
            if resto:
                print(json.dumps([{k: v for k, v in d.items() if k != "caminho"} for d in itens],
                                 ensure_ascii=False, indent=2))
            for d in ([] if resto else itens):
                texto = f"{d['mac']}  {d['alias']}"
                if d["alias"] != d["nome"]:
                    texto += "  (" + _("nome: {n}").format(n=d["nome"]) + ")"
                print(texto)
        elif cmd in ("apelido", "alias") and len(resto) == 2:
            definir_alias(_achar(resto[0])["caminho"], resto[1])
        elif cmd in ("conectar", "connect", "desconectar", "disconnect") and len(resto) == 1:
            metodo = "Connect" if cmd in ("conectar", "connect") else "Disconnect"
            _chamar(_achar(resto[0])["caminho"], "org.bluez.Device1", metodo, None, None, TEMPO_CONEXAO)
        else:
            _sair(USO, 2)
    except GLib.Error as e:
        _sair(erro_legivel(e.message), 1)


def teste():
    obj = {"/org/bluez/hci0/dev_AA": {"org.bluez.Device1": {"Address": "AA", "Name": "Fone", "Alias": "Fone Azul",
                                                              "Paired": True, "Connected": True}},
           "/org/bluez/hci0/dev_BB": {"org.bluez.Device1": {"Address": "BB", "Name": "Novo", "Paired": False}},
           "/org/bluez/hci0": {"org.bluez.Adapter1": {"Powered": True}}}
    assert dispositivos(obj) == [{"caminho": "/org/bluez/hci0/dev_AA", "mac": "AA", "nome": "Fone",
                                  "alias": "Fone Azul", "conectado": True}]
    assert classificar(None) == "sem_servico"
    assert classificar({"/x": {"org.bluez.Device1": {}}}) == "sem_adaptador"
    assert classificar({"/a": {"org.bluez.Adapter1": {"Powered": False}}}) == "desligado"
    assert classificar({"/a": {"org.bluez.Adapter1": {"Powered": True}}}) == "vazio"
    assert classificar(obj) == "ok"
    assert caminho_adaptador(obj) == "/org/bluez/hci0"
    assert caminho_adaptador({}) is None
