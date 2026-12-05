"""Módulo DNS: troca o servidor DNS dos perfis de rede (NetworkManager), com opção de bloquear anúncios."""
import subprocess
import sys
import threading

from comum import _, anunciar, erro_legivel, rodar, rotular, vazio

NOME = "DNS"
DESCRICAO = "Troca o servidor DNS da sua rede: Cloudflare, Google, Quad9 ou AdGuard (bloqueia anúncios)."
ICONE = "network-wired-symbolic"
REQUISITOS = ["nmcli"]
CATEGORIA = "avancado"

# id -> (nome, IPv4, IPv6); "auto" usa o DNS que a rede entrega
PROVEDORES = {
    "auto": (_("Automático (o da rede)"), [], []),
    "cloudflare": ("Cloudflare", ["1.1.1.1", "1.0.0.1"], ["2606:4700:4700::1111", "2606:4700:4700::1001"]),
    "google": ("Google", ["8.8.8.8", "8.8.4.4"], ["2001:4860:4860::8888", "2001:4860:4860::8844"]),
    "quad9": ("Quad9", ["9.9.9.9", "149.112.112.112"], ["2620:fe::fe", "2620:fe::9"]),
    "adguard": (_("AdGuard (bloqueia anúncios)"), ["94.140.14.14", "94.140.15.15"],
                ["2a10:50c0::ad1:ff", "2a10:50c0::ad2:ff"]),
}
TIPOS = ("802-11-wireless", "802-3-ethernet")  # Wi-Fi e cabo; pontes, Docker e VPN ficam de fora


def _nmcli(*args):
    r = rodar(["nmcli", "--escape", "no", *args], capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip() or "nmcli")
    return r.stdout


def perfis(saida):
    """Saída de `nmcli -t -f UUID,TYPE,NAME connection show` -> perfis de Wi-Fi e cabo, por nome."""
    achados = []
    for linha in saida.splitlines():
        partes = linha.split(":", 2)  # o NOME vem por último e pode ter ':'
        if len(partes) == 3 and partes[1] in TIPOS:
            achados.append({"uuid": partes[0], "tipo": partes[1], "nome": partes[2]})
    return sorted(achados, key=lambda p: p["nome"].lower())


def provedor_de(saida):
    """Saída de `nmcli -g ipv4.dns,ipv4.ignore-auto-dns,ipv6.dns,ipv6.ignore-auto-dns` -> id do provedor,
    "auto" ou "outro" (DNS escolhido à mão)."""
    linhas = (saida.split("\n") + [""] * 4)[:4]
    v4 = [d for d in linhas[0].split(",") if d]
    v6 = [d for d in linhas[2].split(",") if d]
    if not v4 and not v6:
        return "auto"
    for pid, (_nome, p4, p6) in PROVEDORES.items():
        if pid != "auto" and v4 == p4 and v6 in (p6, []):
            return pid
    return "outro"


def comando_aplicar(uuid, pid):
    _nome, v4, v6 = PROVEDORES[pid]
    auto = "no" if pid == "auto" else "yes"  # "yes" = ignora o DNS que a rede entrega
    return ["nmcli", "connection", "modify", uuid,
            "ipv4.dns", ",".join(v4), "ipv4.ignore-auto-dns", auto,
            "ipv6.dns", ",".join(v6), "ipv6.ignore-auto-dns", auto]


def ativos():
    return {l.split(":", 1)[0] for l in _nmcli("-t", "-f", "UUID", "connection", "show", "--active").split()}


def listar():
    saida = _nmcli("-t", "-f", "UUID,TYPE,NAME", "connection", "show")
    em_uso = ativos()
    resultado = []
    for p in perfis(saida):
        atual = _nmcli("-g", "ipv4.dns,ipv4.ignore-auto-dns,ipv6.dns,ipv6.ignore-auto-dns",
                       "connection", "show", p["uuid"])
        resultado.append({**p, "provedor": provedor_de(atual), "ativo": p["uuid"] in em_uso})
    return resultado


def aplicar(uuid, pid, ativo):
    """Grava o DNS no perfil; se ele está conectado, reconecta (a rede cai por alguns segundos)."""
    r = rodar(comando_aplicar(uuid, pid), capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or "nmcli")
    if ativo:
        r = rodar(["nmcli", "connection", "up", uuid], capture_output=True, text=True, timeout=60)
        if r.returncode:
            raise RuntimeError(r.stderr.strip() or "nmcli")


def aplicar_varias(mudancas):
    """Aplica uma lista de (rede, provedor), a conectada por último (ela reconecta e a rede cai por alguns
    segundos). Devolve (feitas, falhas) com [(rede, provedor)] e [(rede, erro)]; uma falha não impede as outras."""
    feitas, falhas = [], []
    for p, pid in sorted(mudancas, key=lambda m: m[0]["ativo"]):
        try:
            aplicar(p["uuid"], pid, p["ativo"])
            feitas.append((p, pid))
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            falhas.append((p, erro_legivel(e)))
    return feitas, falhas


def resumo(feitas, falhas):
    """Frase para dizer o que aconteceu em aplicar_varias."""
    texto = _("DNS alterado em {n} rede(s).").format(n=len(feitas)) if feitas else ""
    if falhas:
        texto += (" " if texto else "") + _("Não consegui mudar: {nomes}.").format(
            nomes="; ".join(f"{p['nome']} ({erro})" for p, erro in falhas))
    return texto


def nome_provedor(pid):
    return PROVEDORES[pid][0] if pid in PROVEDORES else _("Personalizado")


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
            self.linhas = {}  # uuid -> (rede, linha, ids), para atualizar a tela sem recarregar
            self.botao = None
            self.todas = Adw.ComboRow(title=_("Mudar todas para"), model=Gtk.StringList.new(
                [_("Escolher…")] + [nome_provedor(i) for i in PROVEDORES]))
            rotular(self.todas, _("Escolher o mesmo servidor DNS para todas as redes"))
            self.todas.connect("notify::selected", self.escolher_todas)
            grupo_todas = Adw.PreferencesGroup()
            grupo_todas.add(self.todas)
            self.lista.add(grupo_todas)
            self.add_named(self.lista, "lista")
            self.connect("map", lambda _w: self.recarregar())

        def recarregar(self):
            try:
                itens = listar()
            except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                self.mostrar_estado(_("Não consegui ler as redes"), _("Confira se o NetworkManager está ativo: {e}")
                                    .format(e=erro_legivel(e)), "network-error-symbolic")
                return
            if not itens:
                self.mostrar_estado(_("Nenhuma rede salva"), _("Conecte-se a uma rede Wi-Fi ou de cabo e volte aqui."),
                                    "network-offline-symbolic")
                return
            if self.grupo:
                self.lista.remove(self.grupo)
            self.grupo = Adw.PreferencesGroup(title=_("Redes salvas"))
            self.botao = Gtk.Button(label=_("Aplicar"), valign=Gtk.Align.CENTER, sensitive=False,
                                    css_classes=["suggested-action"])
            rotular(self.botao, _("Aplicar o DNS escolhido nas redes alteradas"))
            self.botao.connect("clicked", self.gravar)
            self.grupo.set_header_suffix(self.botao)
            self.linhas = {}
            self.descrever()
            for p in itens:
                self.grupo.add(self.linha(p))
            self.lista.add(self.grupo)
            self.set_visible_child_name("lista")

        def descrever(self, aviso=""):
            self.grupo.set_description(
                _("Escolha o DNS de cada rede e clique em Aplicar. A rede conectada reinicia por alguns segundos.")
                + ("\n\n" + aviso if aviso else ""))

        def mostrar_estado(self, titulo, descricao, icone):
            antiga = self.get_child_by_name("estado")
            if antiga:
                self.remove(antiga)
            self.add_named(vazio(titulo, descricao, icone), "estado")
            self.set_visible_child_name("estado")

        def linha(self, p):
            ids = list(PROVEDORES)
            if p["provedor"] == "outro":
                ids.append("outro")
            modelo = Gtk.StringList.new([nome_provedor(i) for i in ids])
            titulo = p["nome"] + (_(" (conectada)") if p["ativo"] else "")
            linha = Adw.ComboRow(title=titulo, model=modelo, selected=ids.index(p["provedor"]))
            rotular(linha, _("Servidor DNS de {n}").format(n=p["nome"]))
            linha.connect("notify::selected", lambda *_a: self.atualizar_botao())
            self.linhas[p["uuid"]] = (p, linha, ids)
            return linha

        def pendentes(self):
            """[(rede, provedor)] das linhas cuja escolha difere do que está gravado ("outro" é só leitura)."""
            escolhas = [(p, ids[linha.get_selected()]) for p, linha, ids in self.linhas.values()]
            return [(p, pid) for p, pid in escolhas if pid not in (p["provedor"], "outro")]

        def atualizar_botao(self):
            self.botao.set_sensitive(bool(self.pendentes()))

        def escolher_todas(self, combo, _p):
            n = combo.get_selected()
            if not n:
                return
            pid = list(PROVEDORES)[n - 1]
            for _p2, linha, ids in self.linhas.values():
                if pid in ids:
                    linha.set_selected(ids.index(pid))
            combo.set_selected(0)  # volta ao "Escolher…" para poder escolher o mesmo de novo

        def gravar(self, botao):
            mudancas = self.pendentes()
            botao.set_sensitive(False)
            self.descrever(_("Aplicando…"))

            def trabalho():
                GLib.idle_add(self.terminou, *aplicar_varias(mudancas))

            threading.Thread(target=trabalho, daemon=True).start()

        def terminou(self, feitas, falhas):
            # Não recarrega a lista: mudanças feitas enquanto aplicava continuam pendentes.
            for p, pid in feitas:
                p["provedor"] = pid
            msg = resumo(feitas, falhas)
            self.descrever(msg)
            self.atualizar_botao()  # as que falharam continuam pendentes, para tentar de novo
            anunciar(self, msg)
            return False

    return Pagina()


USO = _("uso: canivety dns listar | aplicar PERFIL {provedores} [--simular] | aplicar-todas {provedores} [--simular]\n"
        "  PERFIL é o nome ou o UUID da rede; \"auto\" volta ao DNS da rede.").format(provedores="|".join(PROVEDORES))


def _sair(msg, codigo):
    print(msg, file=sys.stderr)
    sys.exit(codigo)


def cli(args):
    if args[:1] in (["-h"], ["--help"]):
        print(USO)
        sys.exit(0)
    simular = "--simular" in args
    args = [a for a in args if a != "--simular"]
    try:
        if args == ["listar"]:
            for p in listar():
                print(f"{p['nome']}  {nome_provedor(p['provedor'])}" + (_("  (conectada)") if p["ativo"] else ""))
        elif len(args) == 3 and args[0] == "aplicar" and args[2] in PROVEDORES:
            alvo = next((p for p in listar() if args[1] in (p["nome"], p["uuid"])), None)
            if not alvo:
                _sair(_("Rede \"{n}\" não encontrada (veja: canivety dns listar).").format(n=args[1]), 1)
            if simular:
                print(" ".join(comando_aplicar(alvo["uuid"], args[2])))
            else:
                aplicar(alvo["uuid"], args[2], alvo["ativo"])
        elif len(args) == 2 and args[0] == "aplicar-todas" and args[1] in PROVEDORES:
            mudancas = [(p, args[1]) for p in listar() if p["provedor"] != args[1]]
            if simular:
                for p, pid in mudancas:
                    print(" ".join(comando_aplicar(p["uuid"], pid)))
            elif not mudancas:
                print(_("Todas as redes já usam {d}.").format(d=nome_provedor(args[1])))
            else:
                feitas, falhas = aplicar_varias(mudancas)
                print(resumo(feitas, falhas))
                if falhas:
                    sys.exit(1)
        else:
            _sair(USO, 2)
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        _sair(erro_legivel(e), 1)


def teste():
    saida = ("u1:802-11-wireless:Casa: 2.4G\nu2:bridge:docker0\nu3:802-3-ethernet:Cabo\nu4:loopback:lo\n")
    assert perfis(saida) == [{"uuid": "u3", "tipo": "802-3-ethernet", "nome": "Cabo"},
                             {"uuid": "u1", "tipo": "802-11-wireless", "nome": "Casa: 2.4G"}]
    assert provedor_de("\nno\n\nno") == "auto"
    assert provedor_de("1.1.1.1,1.0.0.1\nyes\n2606:4700:4700::1111,2606:4700:4700::1001\nyes") == "cloudflare"
    assert provedor_de("94.140.14.14,94.140.15.15\nyes\n\nyes") == "adguard"  # IPv6 vazio também vale
    assert provedor_de("10.0.0.1\nyes\n\nno") == "outro"
    cmd = comando_aplicar("u1", "google")
    assert cmd[:4] == ["nmcli", "connection", "modify", "u1"] and "8.8.8.8,8.8.4.4" in cmd and "yes" in cmd
    global aplicar
    original, chamadas = aplicar, []

    def falso(uuid, pid, ativo):
        if uuid == "ruim":
            raise RuntimeError("falhou")
        chamadas.append((uuid, ativo))

    aplicar = falso
    try:
        redes = [{"uuid": "a", "nome": "A", "provedor": "auto", "ativo": True},
                 {"uuid": "b", "nome": "B", "provedor": "cloudflare", "ativo": False},
                 {"uuid": "ruim", "nome": "R", "provedor": "google", "ativo": False},
                 {"uuid": "c", "nome": "C", "provedor": "outro", "ativo": False}]
        feitas, falhas = aplicar_varias([(redes[0], "google"), (redes[2], "adguard"), (redes[3], "cloudflare")])
        assert [(p["uuid"], pid) for p, pid in feitas] == [("c", "cloudflare"), ("a", "google")], feitas  # conectada por último
        assert chamadas == [("c", False), ("a", True)] and [p["uuid"] for p, _e in falhas] == ["ruim"]
        assert "R (falhou)" in resumo(feitas, falhas)
        assert aplicar_varias([]) == ([], [])
    finally:
        aplicar = original
    assert comando_aplicar("u1", "auto")[5:7] == ["", "ipv4.ignore-auto-dns"] and "no" in comando_aplicar("u1", "auto")
