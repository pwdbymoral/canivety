import Adw from 'gi://Adw?version=1';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Gtk from 'gi://Gtk?version=4.0';
import Pango from 'gi://Pango';

Adw.init();

const APP_ID = 'dev.wolfgnome.gui';
const SAMPLE_SECONDS = 5;
const INSIGHT_WINDOW_SECONDS = 5 * 60;
const INSIGHT_MIN_SAMPLES = 12;
const INSIGHT_MAX_SAMPLES = INSIGHT_WINDOW_SECONDS / SAMPLE_SECONDS;
const LOG_REFRESH_SECONDS = 30;
const STATE_DIR = GLib.build_filenamev([GLib.get_user_state_dir(), 'wolf-gnome-gui']);
const HISTORY_FILE = GLib.build_filenamev([STATE_DIR, 'metrics.json']);
const HISTORY_MAX_AGE_DAYS = 30;
const HISTORY_MAX_GAMES = 100;
const HELPER_PATH = '/usr/libexec/wolf-gnome-gui-helper';
const GPU_USAGE_HELP = 'Tempo em que a GPU está executando trabalho. Uso alto durante o jogo é normal. Se os FPS estiverem abaixo do desejado com a GPU alta, reduza escala de resolução, ray tracing ou efeitos pesados. Se os FPS estiverem acima do alvo e a GPU tiver folga, aumente esses detalhes aos poucos; se os FPS estiverem baixos com uso baixo, confira limite de FPS ou gargalo de CPU.';
const VRAM_HELP = 'Memória de vídeo ocupada pela placa inteira, incluindo jogo e outros aplicativos. Se estiver perto da capacidade e houver travadinhas ou aviso de falta de memória, reduza qualidade de texturas, resolução ou ray tracing; uso alto sem sintomas não exige ajuste.';
const TEMPERATURE_HELP = 'Temperatura atual da GPU. Quando o driver informa a margem até o limite térmico, a cor usa essa leitura; sem ela, as faixas abaixo de 70 °C, 70–84 °C e 85 °C ou mais são apenas orientativas. Se a GPU chega ao limite e o desempenho cai, limite os FPS e confira a ventilação.';
const POWER_HELP = 'Potência elétrica instantânea da GPU; a porcentagem compara com a referência em watts exibida ao lado. Consumo alto durante o jogo é normal. Para reduzir calor, ruído ou gasto, limite os FPS/V-Sync; reduza os gráficos se também quiser diminuir a carga. Se temperatura e desempenho estão bons, não precisa perseguir um número menor.';

function label(text, style = []) {
    const widget = new Gtk.Label({ label: String(text).trim(), xalign: 0, css_classes: style });
    widget.set_wrap(true);
    widget.set_wrap_mode(Gtk.WrapMode.WORD_CHAR);
    widget.set_max_width_chars(100);
    return widget;
}

const textEncoder = new TextEncoder();
const textDecoder = new TextDecoder();

function paragraph(text) {
    const content = String(text).trim().split(/\s+/).join(' ');
    const widget = label(content, ['dim-label']);
    widget.set_hexpand(true);
    widget.set_max_width_chars(-1);
    const bytes = textEncoder.encode(content);
    let previousWidth = 0;
    // Reflow whenever the allocated width changes instead of running every frame.
    // set_text keeps the same allocation, so the previousWidth guard avoids re-entry.
    const reflow = () => {
        const width = widget.get_width();
        if (width <= 0 || width === previousWidth)
            return;
        previousWidth = width;
        const layout = widget.create_pango_layout(content);
        layout.set_width(width * Pango.SCALE);
        layout.set_wrap(Pango.WrapMode.WORD_CHAR);
        widget.set_text(layout.get_lines_readonly().map(line => {
            const start = line.get_start_index();
            return textDecoder.decode(bytes.slice(start, start + line.get_length())).trim();
        }).join('\n'));
    };
    widget.connect('notify::width', reflow);
    return widget;
}

function parseMetric(raw) {
    const text = String(raw ?? '').trim();
    if (!text || text === '-' || /^n\/a$/i.test(text) || /not supported/i.test(text))
        return null;
    const value = Number.parseFloat(text.replace(',', '.'));
    return Number.isFinite(value) ? value : null;
}

function formatMetric(value, suffix = '', digits = 0) {
    if (!Number.isFinite(value))
        return '—';
    return `${value.toFixed(digits)}${suffix}`;
}

function percentOf(value, total) {
    return Number.isFinite(value) && Number.isFinite(total) && total > 0
        ? value / total * 100
        : null;
}

function percentageLevel(value) {
    if (!Number.isFinite(value))
        return null;
    return value >= 85 ? 'error' : value >= 60 ? 'warning' : 'success';
}

// shortcut: broad temperature bands only when the driver does not expose a model-specific thermal margin.
function temperatureLevel(value, margin = null) {
    if (!Number.isFinite(value))
        return null;
    if (Number.isFinite(margin))
        return margin <= 0 ? 'error' : margin <= 5 ? 'warning' : 'success';
    return value >= 85 ? 'error' : value >= 70 ? 'warning' : 'success';
}

const LEVEL_NAMES = { success: 'normal', warning: 'atenção', error: 'crítico' };
const LEVEL_SUFFIX = /\s\((normal|atenção|crítico)\)$/;

function setAccessibleLabel(widget, text) {
    if (widget.update_property)
        widget.update_property([Gtk.AccessibleProperty.LABEL], [text]);
}

// Screen readers and keyboard users get the explanation as description; the tooltip stays for mouse users.
function describeMetric(widget, level) {
    if (!widget.update_property)
        return;
    const parts = [widget.helpText, level ? `Nível: ${LEVEL_NAMES[level]}.` : null].filter(Boolean);
    if (parts.length)
        widget.update_property([Gtk.AccessibleProperty.DESCRIPTION], [parts.join(' ')]);
}

function setAccessibleDescription(widget, text) {
    widget.helpText = text;
    describeMetric(widget, widget.metricLevel ?? null);
}

// Colour alone does not carry the level: the value also gets a visible text suffix.
function setMetricLevel(widget, level) {
    for (const name of ['success', 'warning', 'error'])
        widget.remove_css_class(name);
    if (level)
        widget.add_css_class(level);
    widget.metricLevel = level ?? null;
    const current = widget.get_text();
    const base = current.replace(LEVEL_SUFFIX, '');
    const text = level ? `${base} (${LEVEL_NAMES[level]})` : base;
    if (text !== current)
        widget.set_text(text);
    describeMetric(widget, widget.metricLevel);
}

// Status text changes are announced to assistive tech only when the text actually changes.
function announce(widget, message) {
    if (widget.announce && Gtk.AccessibleAnnouncementPriority)
        widget.announce(message, Gtk.AccessibleAnnouncementPriority.MEDIUM);
}

function setStatusText(widget, text) {
    if (widget.get_text() === text)
        return;
    widget.set_text(text);
    announce(widget, text);
}

function helpButton(title, text) {
    const content = label(text);
    content.set_max_width_chars(48);
    content.set_margin_top(12);
    content.set_margin_bottom(12);
    content.set_margin_start(12);
    content.set_margin_end(12);
    const popover = new Gtk.Popover();
    popover.set_child(content);
    const button = new Gtk.MenuButton({
        icon_name: 'dialog-information-symbolic',
        css_classes: ['flat'],
        valign: Gtk.Align.CENTER,
        tooltip_text: `Ajuda: ${title}`,
    });
    button.set_popover(popover);
    setAccessibleLabel(button, `Ajuda: ${title}`);
    return button;
}

function emptyHistory() {
    return { version: 1, games: {} };
}

// Drop games not seen for a while and cap the total, keeping the most recent by lastSeen,
// so metrics.json cannot grow without bound across long-running or repeated sessions.
function pruneHistory(history) {
    const cutoff = Date.now() - HISTORY_MAX_AGE_DAYS * 24 * 60 * 60 * 1000;
    let entries = Object.entries(history.games)
        .filter(([, game]) => {
            const seen = new Date(game?.lastSeen).getTime();
            return !Number.isFinite(seen) || seen >= cutoff;
        })
        .sort((a, b) => String(b[1].lastSeen).localeCompare(String(a[1].lastSeen)));
    if (entries.length > HISTORY_MAX_GAMES)
        entries = entries.slice(0, HISTORY_MAX_GAMES);
    history.games = Object.fromEntries(entries);
    return history;
}

function loadHistory() {
    try {
        const [, contents] = GLib.file_get_contents(HISTORY_FILE);
        const data = JSON.parse(new TextDecoder().decode(contents));
        if (data?.version === 1 && data.games && typeof data.games === 'object') {
            // Old versions accidentally stored Wine's idle desktop process as a game.
            delete data.games['explorer.exe'];
            return pruneHistory(data);
        }
    } catch (_) {
        // A missing or unreadable history starts empty; the next sample writes a valid file.
    }
    return emptyHistory();
}

function saveHistory(history) {
    pruneHistory(history);
    GLib.mkdir_with_parents(STATE_DIR, 0o700);
    GLib.file_set_contents(HISTORY_FILE, JSON.stringify(history));
}

function gameName(pid, reportedName) {
    if (reportedName.toLowerCase().endsWith('.exe'))
        return reportedName;
    try {
        const [, contents] = GLib.file_get_contents(`/proc/${pid}/cmdline`);
        const executable = new TextDecoder().decode(contents).split('\0', 1)[0];
        const name = executable.replace(/\\/g, '/').split('/').at(-1);
        return name?.toLowerCase().endsWith('.exe') ? name : null;
    } catch (_) {
        return null;
    }
}

function runCommand(argv) {
    return new Promise(resolve => {
        let proc;
        try {
            proc = Gio.Subprocess.new(
                argv,
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE,
            );
        } catch (error) {
            resolve({ ok: false, stdout: '', stderr: String(error) });
            return;
        }

        let timeoutId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 8, () => {
            timeoutId = 0;
            proc.force_exit();
            return GLib.SOURCE_REMOVE;
        });
        proc.communicate_utf8_async(null, null, (subprocess, result) => {
            if (timeoutId)
                GLib.source_remove(timeoutId);
            try {
                const [, stdout, stderr] = subprocess.communicate_utf8_finish(result);
                resolve({
                    ok: subprocess.get_successful(),
                    stdout: stdout ?? '',
                    stderr: stderr ?? '',
                });
            } catch (error) {
                resolve({ ok: false, stdout: '', stderr: String(error) });
            }
        });
    });
}

function parsePmon(output) {
    const processes = [];
    for (const line of output.split(/\r?\n/)) {
        const trimmed = line.trim();
        if (!trimmed || trimmed.startsWith('#'))
            continue;
        const fields = trimmed.split(/\s+/);
        if (fields.length < 8 || !/^\d+$/.test(fields[0]) || !/^\d+$/.test(fields[1]))
            continue;

        const pid = Number(fields[1]);
        const gpu = parseMetric(fields[3]);
        const memory = parseMetric(fields[4]);
        const encoder = parseMetric(fields[5]);
        const decoder = parseMetric(fields[6]);
        if (![gpu, memory, encoder, decoder].some(Number.isFinite))
            continue;
        const name = gameName(pid, fields.at(-1));
        if (!name)
            continue;

        processes.push({
            pid,
            name,
            gpu,
            memory,
            encoder,
            decoder,
        });
    }
    return processes;
}

function parseProcessMemory(output) {
    const memory = new Map();
    for (const line of output.split(/\r?\n/)) {
        const fields = line.split(',').map(part => part.trim());
        if (fields.length < 2 || !/^\d+$/.test(fields[0]))
            continue;
        memory.set(Number(fields[0]), parseMetric(fields[1]));
    }
    return memory;
}

function parseGpu(output) {
    const row = output.trim().split(/\r?\n/)[0];
    if (!row)
        return null;
    const fields = row.split(',').map(part => parseMetric(part));
    if (fields.length < 8)
        return null;
    const hasThermalMargin = fields.length >= 9;
    const offset = hasThermalMargin ? 1 : 0;
    return {
        utilization: fields[0],
        temperature: fields[1],
        temperatureMargin: hasThermalMargin ? fields[2] : null,
        power: fields[2 + offset],
        powerLimit: fields[3 + offset],
        powerDefaultLimit: fields[4 + offset],
        powerMaxLimit: fields[5 + offset],
        memoryUsed: fields[6 + offset],
        memoryTotal: fields[7 + offset],
    };
}

function addAverage(game, key, value) {
    if (!Number.isFinite(value))
        return;
    game.metrics ??= {};
    game.metrics[key] ??= { sum: 0, count: 0 };
    game.metrics[key].sum += value;
    game.metrics[key].count += 1;
}

function average(game, key) {
    const metric = game.metrics?.[key];
    return metric?.count ? metric.sum / metric.count : null;
}

function averageSamples(samples, key) {
    const values = samples.map(sample => sample[key]).filter(Number.isFinite);
    return values.length >= INSIGHT_MIN_SAMPLES
        ? values.reduce((sum, value) => sum + value, 0) / values.length
        : null;
}

function gameInsights(game) {
    const insights = [];
    const cutoff = Date.now() - INSIGHT_WINDOW_SECONDS * 1000;
    const samples = (Array.isArray(game.recentSamples) ? game.recentSamples : [])
        .filter(sample => sample && Number.isFinite(sample.at) && sample.at >= cutoff && sample.at <= Date.now());
    if (samples.length < INSIGHT_MIN_SAMPLES) {
        return [{
            title: 'Coletando dados recentes',
            body: `Os insights aparecem após ${INSIGHT_MIN_SAMPLES} coletas recentes (cerca de 1 minuto). As médias acumuladas continuam abaixo.`,
        }];
    }

    const gpuLoad = averageSamples(samples, 'processGpu');
    const memoryActivity = averageSamples(samples, 'processMemory');
    const vramUsed = averageSamples(samples, 'gpuVram');
    const vramCapacity = averageSamples(samples, 'gpuVramCapacity');
    const vramPercent = percentOf(vramUsed, vramCapacity);
    const thermalMargin = averageSamples(samples, 'gpuTemperatureMargin');

    if (Number.isFinite(thermalMargin) && thermalMargin <= 0) {
        insights.push({
            title: 'Margem térmica no limite informado pelo driver',
            body: 'Isso pode levar a GPU a reduzir os clocks para esfriar. A média não prova perda de desempenho; se houver quedas de FPS, confira ventilação e limite de FPS.',
        });
    }

    if (Number.isFinite(vramPercent) && vramPercent >= 85) {
        insights.push({
            title: 'Pouca folga de VRAM',
            body: `A placa usou em média ${formatMetric(vramUsed, ' MiB')} de ${formatMetric(vramCapacity, ' MiB')} (${formatMetric(vramPercent, '%')}); esse total inclui outros aplicativos. Uso alto sozinho não prova gargalo. Se houver travadinhas ou texturas demorando a carregar, feche outros apps que usam a GPU ou reduza a qualidade das texturas.`,
        });
    }

    if (Number.isFinite(gpuLoad)) {
        if (gpuLoad < 60) {
            insights.push({
                title: 'Possível folga na GPU',
                body: `O processo usou os núcleos gráficos em média ${formatMetric(gpuLoad, '%', 1)} do tempo. Isso também pode ocorrer por limite de FPS/V-Sync ou por limite fora da GPU; sem FPS, frametime e CPU não dá para distinguir. Se os FPS ficam acima da meta com estabilidade, teste aumentar uma opção visual por vez e compare.`,
            });
        } else if (gpuLoad >= 85) {
            insights.push({
                title: 'GPU bem ocupada',
                body: `O processo usou os núcleos gráficos em média ${formatMetric(gpuLoad, '%', 1)} do tempo. Isso é comum em jogos e não é problema por si só. Se os FPS ficam abaixo da meta, teste reduzir escala de resolução, ray tracing ou efeitos; se a meta é mantida, não precisa ajustar.`,
            });
        }
    }

    if (Number.isFinite(memoryActivity) && memoryActivity >= 85) {
        insights.push({
            title: 'Atividade alta da memória da GPU',
            body: `O processo acessou a memória da placa em média ${formatMetric(memoryActivity, '%', 1)} do tempo; isso mede atividade, não VRAM ocupada. Se os FPS estão abaixo da meta, teste reduzir resolução ou anti-aliasing.`,
        });
    }

    if (!insights.length) {
        const hasMetrics = [gpuLoad, memoryActivity, vramPercent, thermalMargin].some(Number.isFinite);
        insights.push(hasMetrics ? {
            title: 'Sem sinal claro de pressão nas médias',
            body: 'As métricas disponíveis não apontam um ajuste específico. Se quiser mudar a qualidade, compare os FPS e a estabilidade antes e depois; esta tela não mede FPS, frametime nem uso da CPU.',
        } : {
            title: 'Métricas recentes insuficientes',
            body: 'O driver ainda não forneceu dados suficientes para sugerir um ajuste. As médias acumuladas continuam disponíveis abaixo.',
        });
    }

    return insights.slice(0, 3);
}

function metricTile(title, value, tooltip) {
    const box = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 5 });
    const header = new Gtk.Box({ orientation: Gtk.Orientation.HORIZONTAL, spacing: 4 });
    const titleLabel = label(title, ['dim-label', 'caption']);
    titleLabel.set_tooltip_text(tooltip);
    setAccessibleDescription(titleLabel, tooltip);
    header.append(titleLabel);
    header.append(helpButton(title, tooltip));
    box.append(header);
    const valueLabel = label(value, ['title-2']);
    valueLabel.set_tooltip_text(tooltip);
    setAccessibleDescription(valueLabel, tooltip);
    box.append(valueLabel);
    return { box, valueLabel };
}

function infoCell(title, value, tooltip, level = null) {
    const box = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 3 });
    const header = new Gtk.Box({ orientation: Gtk.Orientation.HORIZONTAL, spacing: 4 });
    const titleLabel = label(title, ['dim-label', 'caption']);
    titleLabel.set_tooltip_text(tooltip);
    setAccessibleDescription(titleLabel, tooltip);
    header.append(titleLabel);
    header.append(helpButton(title, tooltip));
    const valueLabel = label(value, ['heading']);
    valueLabel.set_tooltip_text(tooltip);
    setAccessibleDescription(valueLabel, tooltip);
    setMetricLevel(valueLabel, level);
    box.append(header);
    box.append(valueLabel);
    box.valueLabel = valueLabel;
    return box;
}

function makeCard(title, subtitle = null) {
    const box = new Gtk.Box({
        orientation: Gtk.Orientation.VERTICAL,
        css_classes: ['card'],
    });
    box.set_margin_top(16);
    box.set_margin_bottom(16);
    box.set_margin_start(16);
    box.set_margin_end(16);
    const content = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 12 });
    content.set_margin_top(16);
    content.set_margin_bottom(16);
    content.set_margin_start(16);
    content.set_margin_end(16);
    box.append(content);
    box.contentBox = content;
    content.append(label(title, ['heading']));
    if (subtitle)
        content.append(label(subtitle, ['dim-label', 'caption']));
    return box;
}

class RootHelper {
    constructor(helperPath, onMessage, onExit) {
        this.helperPath = helperPath;
        this.onMessage = onMessage;
        this.onExit = onExit;
        this.pending = new Map();
        this.nextId = 1;
        this.closed = false;
    }

    start() {
        try {
            const launcher = new Gio.SubprocessLauncher({
                flags: Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE,
            });
            this.proc = launcher.spawnv([
                'pkexec', this.helperPath,
            ]);
            this.stdin = this.proc.get_stdin_pipe();
            this.stdout = new Gio.DataInputStream({ base_stream: this.proc.get_stdout_pipe() });
            this.readNext();
            this.request('get_status');
        } catch (error) {
            this.closed = true;
            this.onExit(String(error));
        }
    }

    request(op, callback = null) {
        if (this.closed || !this.stdin)
            return;
        const id = this.nextId++;
        if (callback)
            this.pending.set(id, callback);
        const bytes = new TextEncoder().encode(`${JSON.stringify({ id, op })}\n`);
        try {
            this.stdin.write_all(bytes, null);
        } catch (error) {
            this.close(String(error));
        }
    }

    readNext() {
        if (this.closed)
            return;
        this.stdout.read_line_async(GLib.PRIORITY_DEFAULT, null, (stream, result) => {
            try {
                const [line] = stream.read_line_finish_utf8(result);
                if (line === null) {
                    this.close('O helper privilegiado foi encerrado.');
                    return;
                }
                const message = JSON.parse(line);
                const callback = this.pending.get(message.id);
                this.pending.delete(message.id);
                if (callback)
                    callback(message);
                this.onMessage?.(message);
                this.readNext();
            } catch (error) {
                this.close(String(error));
            }
        });
    }

    close(reason = '') {
        if (this.closed)
            return;
        this.closed = true;
        try {
            this.stdin?.close(null);
        } catch (_) {
            // The helper may already have exited.
        }
        for (const callback of this.pending.values())
            callback({ ok: false, error: reason || 'Helper indisponível.' });
        this.pending.clear();
        this.onExit(reason);
    }
}

const Dashboard = GObject.registerClass(class Dashboard extends Adw.ApplicationWindow {
    constructor(application) {
        super({
            application,
            title: 'Wolf',
            default_width: 1080,
            default_height: 850,
        });
        this.history = loadHistory();
        this.serviceReady = false;
        this.serviceState = 'unknown';
        this.sampling = false;
        this.thermalMarginSupported = null;

        const toolbar = new Adw.ToolbarView();
        const header = new Adw.HeaderBar({
            title_widget: new Adw.WindowTitle({
                title: 'Wolf',
                subtitle: 'Painel local de streaming',
            }),
        });
        toolbar.add_top_bar(header);

        this.toastOverlay = new Adw.ToastOverlay();
        this.toastOverlay.set_child(this.buildContent());
        toolbar.set_content(this.toastOverlay);
        this.set_content(toolbar);

        this.helper = new RootHelper(
            HELPER_PATH,
            null,
            reason => this.onHelperExit(reason),
        );
        this.helper.start();

        this.refreshService();
        this.refreshLogs();
        this.refreshSessions();
        this.sampleGpu();
        GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, SAMPLE_SECONDS, () => {
            this.refreshService();
            this.refreshSessions();
            this.sampleGpu();
            return GLib.SOURCE_CONTINUE;
        });
        GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, LOG_REFRESH_SECONDS, () => {
            this.refreshLogs();
            return GLib.SOURCE_CONTINUE;
        });
        this.connect('close-request', () => {
            this.helper.close();
            return false;
        });
    }

    buildContent() {
        this.pageStack = new Gtk.Stack({
            transition_type: Gtk.StackTransitionType.CROSSFADE,
            vexpand: true,
        });
        this.pageStack.add_titled(this.buildControlPage(), 'control', 'Controle');
        this.pageStack.add_titled(this.buildPerformancePage(), 'performance', 'Desempenho');

        const switcher = new Gtk.StackSwitcher({
            stack: this.pageStack,
            halign: Gtk.Align.CENTER,
            margin_top: 8,
            margin_bottom: 4,
        });
        const content = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 4 });
        content.append(switcher);
        content.append(this.pageStack);
        return content;
    }

    buildControlPage() {
        const page = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 8 });
        page.set_margin_top(20);
        page.set_margin_bottom(28);
        page.set_margin_start(20);
        page.set_margin_end(20);

        page.append(label('Controle e telemetria', ['title-1']));
        const description = paragraph('Wolf, sessões e GPU ao vivo. Cores de carga: verde <60%, amarelo 60–84%, vermelho ≥85%.');
        page.append(description);

        const overview = new Gtk.Grid({ column_spacing: 12, row_spacing: 12, column_homogeneous: true });
        this.buildServiceCard(overview);
        this.buildSessionCard(overview);
        page.append(overview);

        const gpu = makeCard('GPU NVIDIA', 'Leituras globais da placa; podem incluir outros aplicativos.');
        const metrics = new Gtk.Grid({ column_spacing: 18, row_spacing: 14, column_homogeneous: true });
        this.gpuTiles = {
            utilization: metricTile('Uso da GPU', '—', GPU_USAGE_HELP),
            memory: metricTile('VRAM usada', '—', VRAM_HELP),
            temperature: metricTile('Temperatura', '—', TEMPERATURE_HELP),
            power: metricTile('Potência', '—', POWER_HELP),
        };
        const entries = Object.values(this.gpuTiles);
        entries.forEach((item, index) => metrics.attach(item.box, index % 2, Math.floor(index / 2), 1, 1));
        gpu.contentBox.append(metrics);
        page.append(gpu);

        const logs = makeCard('Erros recentes', 'Avisos do Wolf e erros do kernel na última hora.');
        this.logsView = new Gtk.TextView({
            editable: false,
            cursor_visible: false,
            monospace: true,
            wrap_mode: Gtk.WrapMode.WORD_CHAR,
            css_classes: ['dim-label'],
        });
        this.logsView.buffer.set_text('Aguardando autorização para ler os registros do sistema…', -1);
        const logsScroller = new Gtk.ScrolledWindow({
            hscrollbar_policy: Gtk.PolicyType.AUTOMATIC,
            vscrollbar_policy: Gtk.PolicyType.AUTOMATIC,
            hexpand: true,
        });
        logsScroller.set_min_content_width(0);
        logsScroller.set_max_content_width(960);
        logsScroller.set_min_content_height(180);
        logsScroller.set_max_content_height(240);
        logsScroller.set_child(this.logsView);
        logs.contentBox.append(logsScroller);
        page.append(logs);

        const scroller = new Gtk.ScrolledWindow({
            hscrollbar_policy: Gtk.PolicyType.NEVER,
            vexpand: true,
        });
        scroller.set_min_content_width(0);
        scroller.set_max_content_width(1080);
        const clamp = new Adw.Clamp();
        clamp.set_maximum_size(1080);
        clamp.set_tightening_threshold(1080);
        clamp.set_child(page);
        scroller.set_child(clamp);
        return scroller;
    }

    buildPerformancePage() {
        const page = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 8 });
        page.set_margin_top(20);
        page.set_margin_bottom(28);
        page.set_margin_start(20);
        page.set_margin_end(20);
        page.append(label('Desempenho médio por jogo', ['title-1']));
        const description = paragraph('Cada item corresponde ao nome de um processo .exe detectado. Métricas totais podem incluir outros aplicativos; a coleta pausa quando o painel fecha.');
        page.append(description);

        this.historyPageStack = new Gtk.Stack({
            transition_type: Gtk.StackTransitionType.CROSSFADE,
            vexpand: true,
        });
        const listPage = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 8 });
        this.historySearchEntry = new Gtk.SearchEntry({
            placeholder_text: 'Buscar jogo ou executável',
            hexpand: true,
        });
        this.historySearchEntry.connect('search-changed', () => this.renderHistory());
        listPage.append(this.historySearchEntry);

        const listCard = makeCard('Jogos registrados');
        this.historyCountLabel = label('0 jogos', ['dim-label', 'caption']);
        listCard.contentBox.append(this.historyCountLabel);
        this.historyRows = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 0 });
        listCard.contentBox.append(this.historyRows);
        listPage.append(listCard);

        this.historyDetailPage = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 8 });
        this.historyPageStack.add_named(listPage, 'list');
        this.historyPageStack.add_named(this.historyDetailPage, 'detail');
        this.historyPageStack.set_visible_child_name('list');
        this.renderHistory();
        page.append(this.historyPageStack);

        const scroller = new Gtk.ScrolledWindow({
            hscrollbar_policy: Gtk.PolicyType.NEVER,
            vexpand: true,
        });
        scroller.set_min_content_width(0);
        scroller.set_max_content_width(1080);
        this.performanceScroller = scroller;
        const clamp = new Adw.Clamp();
        clamp.set_maximum_size(1080);
        clamp.set_tightening_threshold(1080);
        clamp.set_child(page);
        scroller.set_child(clamp);
        return scroller;
    }

    buildServiceCard(grid) {
        const card = makeCard('Serviço Wolf');
        this.serviceStatus = label('Solicitando autorização…', ['title-3']);
        this.serviceDetail = label('O helper fica ativo somente enquanto a janela estiver aberta.', ['dim-label', 'caption']);
        const buttons = new Gtk.Box({ orientation: Gtk.Orientation.HORIZONTAL, spacing: 8 });
        this.startButton = new Gtk.Button({ label: 'Iniciar', css_classes: ['suggested-action'] });
        this.stopButton = new Gtk.Button({ label: 'Parar', css_classes: ['destructive-action'] });
        this.startButton.set_sensitive(false);
        this.stopButton.set_sensitive(false);
        this.startButton.connect('clicked', () => this.controlService('start'));
        this.stopButton.connect('clicked', () => this.controlService('stop'));
        buttons.append(this.startButton);
        buttons.append(this.stopButton);
        card.contentBox.append(this.serviceStatus);
        card.contentBox.append(this.serviceDetail);
        card.contentBox.append(buttons);
        grid.attach(card, 0, 0, 1, 1);
    }

    buildSessionCard(grid) {
        const card = makeCard('Sessões Moonlight');
        this.sessionStatus = label('Consultando a API local do Wolf…', ['title-3']);
        this.sessionRows = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 10 });
        card.contentBox.append(this.sessionStatus);
        card.contentBox.append(this.sessionRows);
        grid.attach(card, 1, 0, 1, 1);
    }

    showToast(message) {
        this.toastOverlay.add_toast(Adw.Toast.new(message));
    }

    refreshService() {
        if (!this.helper || this.helper.closed)
            return;
        this.helper.request('get_status', message => {
            if (!message.ok) {
                setStatusText(this.serviceStatus, 'Indisponível');
                setStatusText(this.serviceDetail, message.error ?? 'Não foi possível consultar o serviço.');
                this.serviceReady = false;
                this.updateServiceButtons();
                return;
            }
            this.serviceReady = true;
            this.serviceState = message.data.state;
            const descriptions = {
                active: 'O serviço está ativo.',
                inactive: 'O serviço está parado.',
                failed: 'O systemd marcou o serviço como falho.',
                activating: 'O systemd está iniciando o serviço.',
                deactivating: 'O systemd está encerrando o serviço.',
            };
            setStatusText(this.serviceStatus, {
                active: 'Rodando', inactive: 'Parado', failed: 'Falhou',
                activating: 'Iniciando…', deactivating: 'Parando…',
            }[this.serviceState] ?? 'Estado desconhecido');
            setStatusText(this.serviceDetail, descriptions[this.serviceState] ?? 'Estado retornado pelo systemd.');
            this.updateServiceButtons();
        });
    }

    updateServiceButtons() {
        this.startButton.set_sensitive(this.serviceReady && this.serviceState !== 'active' && this.serviceState !== 'activating');
        this.stopButton.set_sensitive(this.serviceReady && (this.serviceState === 'active' || this.serviceState === 'activating'));
    }

    controlService(op) {
        this.startButton.set_sensitive(false);
        this.stopButton.set_sensitive(false);
        this.helper.request(op, message => {
            if (!message.ok) {
                const error = message.error ?? 'Falha ao controlar o serviço Wolf.';
                this.showToast(error);
                announce(this.serviceDetail, error);
                this.refreshService();
                return;
            }
            const sent = op === 'start' ? 'Solicitação de início enviada.' : 'Solicitação de parada enviada.';
            this.showToast(sent);
            announce(this.serviceDetail, sent);
            this.refreshService();
        });
    }

    refreshLogs() {
        if (!this.helper || this.helper.closed)
            return;
        this.helper.request('get_logs', message => {
            if (!message.ok) {
                this.logsView.buffer.set_text(message.error ?? 'Registros indisponíveis.', -1);
                return;
            }
            const wolf = message.data.wolf || 'Sem avisos recentes do Wolf.';
            const kernel = message.data.kernel || 'Sem erros recentes do kernel.';
            this.logsView.buffer.set_text(`Wolf\n${wolf}\n\nKernel\n${kernel}`, -1);
        });
    }

    refreshSessions() {
        if (!this.helper || this.helper.closed)
            return;
        this.helper.request('get_sessions', message => {
            if (!message.ok) {
                this.renderSessions([], message.error ?? 'API local indisponível.');
                return;
            }
            this.renderSessions(message.data.sessions ?? []);
        });
    }

    renderSessions(sessions, error = '') {
        const snapshot = JSON.stringify({ sessions, error });
        if (snapshot === this.sessionSnapshot)
            return;
        this.sessionSnapshot = snapshot;
        while (this.sessionRows.get_first_child())
            this.sessionRows.remove(this.sessionRows.get_first_child());

        if (error) {
            setStatusText(this.sessionStatus, 'API local indisponível');
            this.sessionRows.append(paragraph(error));
            return;
        }
        if (!sessions.length) {
            setStatusText(this.sessionStatus, 'Nenhuma sessão ativa');
            return;
        }

        setStatusText(this.sessionStatus, `${sessions.length} sessão${sessions.length === 1 ? '' : 'ões'} ativa${sessions.length === 1 ? '' : 's'}`);
        for (const session of sessions) {
            const row = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 4 });
            const title = label(`${session.app_id} · ${session.client_id}`, ['heading']);
            const hasResolution = Number.isFinite(session.video_width) && Number.isFinite(session.video_height);
            const resolution = hasResolution ? `${session.video_width} × ${session.video_height}` : 'Resolução não informada';
            const refreshRate = Number.isFinite(session.video_refresh_rate) ? ` · ${session.video_refresh_rate} Hz` : '';
            row.append(title);
            row.append(label(`${resolution}${refreshRate}`, ['dim-label', 'caption']));
            this.sessionRows.append(row);
        }
    }

    onHelperExit(reason) {
        this.serviceReady = false;
        setStatusText(this.serviceStatus, 'Sem acesso privilegiado');
        setStatusText(this.serviceDetail, reason || 'A autorização foi recusada ou o helper foi encerrado.');
        this.updateServiceButtons();
        this.logsView.buffer.set_text('Registros do sistema indisponíveis sem autorização. A telemetria local continua ativa.', -1);
        this.renderSessions([], 'Sessões indisponíveis sem o helper privilegiado.');
    }

    async sampleGpu() {
        if (this.sampling)
            return;
        this.sampling = true;
        const queryGpu = includeThermalMargin => runCommand([
            'nvidia-smi',
            `--query-gpu=utilization.gpu,temperature.gpu,${includeThermalMargin ? 'temperature.gpu.tlimit,' : ''}power.draw,power.limit,power.default_limit,power.max_limit,memory.used,memory.total`,
            '--format=csv,noheader,nounits',
        ]);
        const includeThermalMargin = this.thermalMarginSupported !== false;
        const [gpuAttempt, pmonResult, processResult] = await Promise.all([
            queryGpu(includeThermalMargin),
            runCommand(['nvidia-smi', 'pmon', '-c', '1', '-s', 'u']),
            runCommand([
                'nvidia-smi',
                '--query-compute-apps=pid,used_memory',
                '--format=csv,noheader,nounits',
            ]),
        ]);
        let gpuResult = gpuAttempt;
        if (includeThermalMargin && !gpuAttempt.ok) {
            // Only drop the thermal-margin column when the driver reports it as
            // unsupported; a transient nvidia-smi failure should just skip this sample.
            if (/tlimit|not supported|invalid|unknown field/i.test(gpuAttempt.stderr)) {
                this.thermalMarginSupported = false;
                gpuResult = await queryGpu(false);
            }
        } else if (includeThermalMargin && gpuAttempt.ok) {
            this.thermalMarginSupported = true;
        }
        this.sampling = false;

        const gpu = gpuResult.ok ? parseGpu(gpuResult.stdout) : null;
        if (!gpu) {
            for (const tile of Object.values(this.gpuTiles)) {
                tile.valueLabel.set_text('Indisponível');
                setMetricLevel(tile.valueLabel, null);
            }
            this.renderHistory();
            return;
        }
        const powerReference = [gpu.powerLimit, gpu.powerDefaultLimit, gpu.powerMaxLimit]
            .find(Number.isFinite) ?? null;
        const powerPercent = percentOf(gpu.power, powerReference);
        const vramPercent = percentOf(gpu.memoryUsed, gpu.memoryTotal);
        this.gpuTiles.utilization.valueLabel.set_text(formatMetric(gpu.utilization, '%'));
        setMetricLevel(this.gpuTiles.utilization.valueLabel, percentageLevel(gpu.utilization));
        this.gpuTiles.memory.valueLabel.set_text(`${formatMetric(gpu.memoryUsed, ' MiB')} / ${formatMetric(gpu.memoryTotal, ' MiB')}${Number.isFinite(vramPercent) ? ` · ${formatMetric(vramPercent, '%')}` : ''}`);
        setMetricLevel(this.gpuTiles.memory.valueLabel, percentageLevel(vramPercent));
        this.gpuTiles.temperature.valueLabel.set_text(formatMetric(gpu.temperature, ' °C'));
        setMetricLevel(this.gpuTiles.temperature.valueLabel, temperatureLevel(gpu.temperature, gpu.temperatureMargin));
        this.gpuTiles.power.valueLabel.set_text(`${formatMetric(gpu.power, ' W', 1)}${Number.isFinite(powerPercent) ? ` · ${formatMetric(powerPercent, '%')} de ${formatMetric(powerReference, ' W', 0)}` : ''}`);
        setMetricLevel(this.gpuTiles.power.valueLabel, percentageLevel(powerPercent));

        const processMemory = processResult.ok ? parseProcessMemory(processResult.stdout) : new Map();
        const games = pmonResult.ok ? parsePmon(pmonResult.stdout) : [];
        const nowMs = Date.now();
        const now = new Date(nowMs).toISOString();
        for (const process of games) {
            const game = this.history.games[process.name] ??= {
                samples: 0,
                lastSeen: now,
                metrics: {},
            };
            game.samples += 1;
            game.lastSeen = now;
            addAverage(game, 'processGpu', process.gpu);
            addAverage(game, 'processMemory', process.memory);
            addAverage(game, 'encoder', process.encoder);
            addAverage(game, 'decoder', process.decoder);
            addAverage(game, 'processVram', processMemory.get(process.pid));
            addAverage(game, 'gpuUtilization', gpu.utilization);
            addAverage(game, 'gpuTemperature', gpu.temperature);
            addAverage(game, 'gpuTemperatureMargin', gpu.temperatureMargin);
            addAverage(game, 'gpuPower', gpu.power);
            addAverage(game, 'gpuPowerReference', powerReference);
            addAverage(game, 'gpuVram', gpu.memoryUsed);
            addAverage(game, 'gpuVramCapacity', gpu.memoryTotal);
            game.recentSamples = (Array.isArray(game.recentSamples) ? game.recentSamples : [])
                .filter(sample => sample && Number.isFinite(sample.at) && sample.at >= nowMs - INSIGHT_WINDOW_SECONDS * 1000 && sample.at <= nowMs)
                .slice(-(INSIGHT_MAX_SAMPLES - 1));
            game.recentSamples.push({
                at: nowMs,
                processGpu: process.gpu,
                processMemory: process.memory,
                gpuVram: gpu.memoryUsed,
                gpuVramCapacity: gpu.memoryTotal,
                gpuTemperatureMargin: gpu.temperatureMargin,
            });
        }

        if (games.length) {
            try {
                saveHistory(this.history);
            } catch (_) {
                this.showToast('Não foi possível salvar o histórico local.');
            }
        }
        this.renderHistory();
    }

    static formatLastSeen(game) {
        const seenAt = new Date(game.lastSeen);
        return Number.isFinite(seenAt.getTime())
            ? seenAt.toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })
            : 'data indisponível';
    }

    historyRowTexts(game) {
        const sampleLabel = game.samples === 1 ? 'coleta' : 'coletas';
        const meta = `${game.samples} ${sampleLabel} · último registro ${Dashboard.formatLastSeen(game)}`;
        const processGpu = average(game, 'processGpu');
        const vram = average(game, 'gpuVram');
        const vramCapacity = average(game, 'gpuVramCapacity');
        const metrics = `GPU do processo ${formatMetric(processGpu, '%', 1)} · VRAM total média ${formatMetric(vram, ' MiB')} / ${formatMetric(vramCapacity, ' MiB')}`;
        return { meta, metrics };
    }

    renderHistory() {
        const allGames = Object.entries(this.history.games)
            .sort((a, b) => b[1].lastSeen.localeCompare(a[1].lastSeen));
        const search = (this.historySearchEntry?.get_text() ?? '')
            .trim()
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '')
            .toLowerCase();
        const games = allGames.filter(([name]) => name
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '')
            .toLowerCase()
            .includes(search));

        // The list is only torn down and rebuilt when its structure changes (the visible
        // set, their order, or the search text). The common 5 s refresh just updates the
        // dynamic labels in place, so there is no flicker, lost hover, or scroll jump.
        const signature = JSON.stringify({ names: games.map(([name]) => name), all: allGames.length, search });
        if (signature === this.historyListSignature && this.historyRowWidgets) {
            for (const [name, game] of games) {
                const widgets = this.historyRowWidgets.get(name);
                if (!widgets)
                    continue;
                const { meta, metrics } = this.historyRowTexts(game);
                widgets.meta.set_text(meta);
                widgets.metrics.set_text(metrics);
            }
        } else {
            this.historyListSignature = signature;
            this.rebuildHistoryList(allGames, games, search);
        }

        const detailVisible = this.historyPageStack?.get_visible_child_name() === 'detail';
        if (this.selectedGameName && this.history.games[this.selectedGameName]) {
            if (detailVisible)
                this.renderSelectedGame();
        } else {
            if (detailVisible)
                this.historyPageStack.set_visible_child_name('list');
            this.selectedGameName = null;
        }
    }

    rebuildHistoryList(allGames, games, search) {
        const scrollPosition = this.performanceScroller?.get_vadjustment().get_value() ?? 0;
        this.historyRowWidgets = new Map();
        while (this.historyRows.get_first_child())
            this.historyRows.remove(this.historyRows.get_first_child());

        this.historyCountLabel.set_text(search ? `${games.length} de ${allGames.length} jogos` : `${allGames.length} jogos`);

        if (!allGames.length) {
            this.historyRows.append(paragraph('Nenhum jogo foi registrado ainda. Abra um jogo enquanto este painel estiver aberto.'));
        } else if (!games.length) {
            this.historyRows.append(paragraph('Nenhum jogo corresponde à busca.'));
        } else {
            games.forEach(([name, game], index) => {
                const rowButton = new Gtk.Button({
                    hexpand: true,
                    halign: Gtk.Align.FILL,
                    css_classes: ['flat'],
                });
                const row = new Gtk.Box({ orientation: Gtk.Orientation.HORIZONTAL, spacing: 12 });
                row.set_margin_top(8);
                row.set_margin_bottom(8);
                row.set_margin_start(4);
                row.set_margin_end(4);

                const icon = new Gtk.Image({ icon_name: 'application-x-executable', pixel_size: 32 });
                icon.set_valign(Gtk.Align.CENTER);
                row.append(icon);

                const text = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 3 });
                text.set_hexpand(true);
                text.set_halign(Gtk.Align.FILL);
                text.append(label(name, ['heading']));
                const { meta, metrics } = this.historyRowTexts(game);
                const metaLabel = label(meta, ['dim-label', 'caption']);
                const metricsLabel = label(metrics, ['dim-label', 'caption']);
                text.append(metaLabel);
                text.append(metricsLabel);
                this.historyRowWidgets.set(name, { meta: metaLabel, metrics: metricsLabel });
                row.append(text);
                row.append(new Gtk.Image({ icon_name: 'go-next-symbolic' }));
                rowButton.set_child(row);
                const rowHelp = 'Abrir médias e insights deste executável. A VRAM total pode incluir outros aplicativos.';
                rowButton.set_tooltip_text(rowHelp);
                setAccessibleLabel(rowButton, `${name}. ${meta}. ${metrics}`);
                setAccessibleDescription(rowButton, rowHelp);
                rowButton.connect('clicked', () => {
                    this.selectedGameName = name;
                    this.renderSelectedGame();
                    this.historyPageStack.set_visible_child_name('detail');
                    this.performanceScroller?.get_vadjustment().set_value(0);
                });
                this.historyRows.append(rowButton);
                if (index < games.length - 1)
                    this.historyRows.append(new Gtk.Separator({ orientation: Gtk.Orientation.HORIZONTAL }));
            });
        }

        if (scrollPosition > 0) {
            GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
                this.performanceScroller?.get_vadjustment().set_value(scrollPosition);
                return GLib.SOURCE_REMOVE;
            });
        }
    }

    selectedGameMetrics(game) {
        const processGpu = average(game, 'processGpu');
        const processMemory = average(game, 'processMemory');
        const processVram = average(game, 'processVram');
        const vramCapacity = average(game, 'gpuVramCapacity');
        const processVramPercent = percentOf(processVram, vramCapacity);
        const gpuUtilization = average(game, 'gpuUtilization');
        const gpuVram = average(game, 'gpuVram');
        const gpuVramPercent = percentOf(gpuVram, vramCapacity);
        const gpuPower = average(game, 'gpuPower');
        const gpuPowerReference = average(game, 'gpuPowerReference');
        const gpuPowerPercent = percentOf(gpuPower, gpuPowerReference);
        const gpuTemperature = average(game, 'gpuTemperature');
        const gpuTemperatureMargin = average(game, 'gpuTemperatureMargin');
        const vramShare = Number.isFinite(processVramPercent) ? ` · ${formatMetric(processVramPercent, '%')}` : '';
        const totalVramShare = Number.isFinite(gpuVramPercent) ? ` · ${formatMetric(gpuVramPercent, '%')}` : '';
        const powerShare = Number.isFinite(gpuPowerPercent) ? ` · ${formatMetric(gpuPowerPercent, '%')} do limite` : '';
        const powerReferenceText = Number.isFinite(gpuPowerReference) ? ` (${formatMetric(gpuPowerReference, ' W', 0)} de referência)` : '';
        return [
            ['GPU do jogo', formatMetric(processGpu, '%', 1), 'Tempo médio em que este processo usou os núcleos gráficos. Uso alto é normal. Se os FPS ficaram abaixo do alvo, reduza escala de resolução, ray tracing ou efeitos. Se os FPS passaram do alvo e a GPU teve folga, aumente esses detalhes aos poucos; FPS baixos com uso baixo podem indicar limite de FPS ou gargalo de CPU.', percentageLevel(processGpu)],
            ['Memória da GPU', formatMetric(processMemory, '%', 1), 'Tempo médio em que este processo acessou a memória da placa; não é a quantidade de VRAM ocupada. Se estiver alto junto com quedas de FPS, tente reduzir resolução ou anti-aliasing; se o jogo está fluido, não precisa mexer.', percentageLevel(processMemory)],
            ['VRAM do jogo', `${formatMetric(processVram, ' MiB')}${vramShare}`, 'VRAM reservada por este processo, quando o driver disponibiliza a leitura. Perto da capacidade, travadinhas ou avisos de memória podem melhorar ao reduzir texturas, resolução ou ray tracing; se sobra VRAM e você quer mais detalhe, aumente a qualidade das texturas aos poucos. Uso alto sozinho não significa problema.', percentageLevel(processVramPercent)],
            ['Encoder de vídeo', formatMetric(average(game, 'encoder'), '%', 1), 'Uso médio do codificador de vídeo da GPU atribuível a este processo; não mede a renderização do jogo. Se gravação ou transmissão tiver perda de quadros, reduza a resolução ou FPS do encoder. O encoder do Wolf/OBS pode aparecer em outro processo.', percentageLevel(average(game, 'encoder'))],
            ['Decoder de vídeo', formatMetric(average(game, 'decoder'), '%', 1), 'Uso médio do decodificador de vídeo da GPU atribuível a este processo, por exemplo em cutscenes. Não mede a renderização do jogo; reduzir os gráficos normalmente não ajuda. Se vídeos engasgarem, feche reproduções simultâneas ou reduza a resolução do vídeo.', percentageLevel(average(game, 'decoder'))],
            ['Uso total da GPU', formatMetric(gpuUtilization, '%', 1), 'Média de ocupação da placa enquanto o jogo estava ativo; inclui outros aplicativos. Se os FPS ficaram baixos com uso alto, reduza escala de resolução, ray tracing ou efeitos. Se os FPS passaram do alvo e a placa teve folga, aumente esses detalhes aos poucos.', percentageLevel(gpuUtilization)],
            ['Potência média', `${formatMetric(gpuPower, ' W', 1)}${powerShare}${powerReferenceText}`, POWER_HELP, percentageLevel(gpuPowerPercent)],
            ['Temperatura média', formatMetric(gpuTemperature, ' °C', 1), TEMPERATURE_HELP, temperatureLevel(gpuTemperature, gpuTemperatureMargin)],
            ['VRAM total média', `${formatMetric(gpuVram, ' MiB')} / ${formatMetric(vramCapacity, ' MiB')}${totalVramShare}`, `Média de VRAM ocupada pela placa inteira, incluindo outros aplicativos. ${VRAM_HELP}`, percentageLevel(gpuVramPercent)],
        ];
    }

    fillInsights(container, game) {
        while (container.get_first_child())
            container.remove(container.get_first_child());
        for (const insight of gameInsights(game)) {
            const insightBox = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 3 });
            insightBox.append(label(insight.title, ['heading']));
            insightBox.append(paragraph(insight.body));
            container.append(insightBox);
        }
    }

    renderSelectedGame() {
        const name = this.selectedGameName;
        const game = this.history.games[name];
        if (!game)
            return;

        const lastSeenText = `Último registro ${Dashboard.formatLastSeen(game)}`;
        const sampleText = `${game.samples} amostras`;
        const metrics = this.selectedGameMetrics(game);

        // Same game already on screen: refresh the live values in place instead of
        // tearing down and recreating every widget on each 5 s sample.
        if (this.detailRenderedName === name && this.detailWidgets) {
            this.detailWidgets.lastSeen.set_text(lastSeenText);
            this.detailWidgets.sampleCount.set_text(sampleText);
            this.fillInsights(this.detailWidgets.insights, game);
            for (const [title, value, , level] of metrics) {
                const valueLabel = this.detailWidgets.cells.get(title);
                if (!valueLabel)
                    continue;
                valueLabel.set_text(value);
                setMetricLevel(valueLabel, level);
            }
            return;
        }

        while (this.historyDetailPage.get_first_child())
            this.historyDetailPage.remove(this.historyDetailPage.get_first_child());

        const header = new Gtk.Box({ orientation: Gtk.Orientation.HORIZONTAL, spacing: 12 });
        const backButton = new Gtk.Button({ css_classes: ['flat'] });
        const backContent = new Gtk.Box({ orientation: Gtk.Orientation.HORIZONTAL, spacing: 6 });
        backContent.append(new Gtk.Image({ icon_name: 'go-previous-symbolic' }));
        backContent.append(label('Jogos registrados'));
        backButton.set_child(backContent);
        backButton.set_tooltip_text('Voltar à lista de jogos');
        setAccessibleLabel(backButton, 'Voltar à lista de jogos');
        backButton.connect('clicked', () => {
            this.historyPageStack.set_visible_child_name('list');
            this.performanceScroller?.get_vadjustment().set_value(0);
        });
        header.append(backButton);
        header.append(label(name, ['title-2']));
        this.historyDetailPage.append(header);

        const gameCard = makeCard('Insights automáticos');
        const lastSeenLabel = label(lastSeenText, ['dim-label', 'caption']);
        const sampleCount = label(sampleText, ['dim-label', 'caption']);
        const sampleHelp = 'Número de coletas salvas enquanto este processo estava usando a GPU. Cada coleta ocorre aproximadamente a cada 5 segundos.';
        sampleCount.set_tooltip_text(sampleHelp);
        setAccessibleDescription(sampleCount, sampleHelp);
        const sampleRow = new Gtk.Box({ orientation: Gtk.Orientation.HORIZONTAL, spacing: 4 });
        sampleRow.append(sampleCount);
        sampleRow.append(helpButton('Coletas', sampleHelp));
        gameCard.contentBox.append(lastSeenLabel);
        gameCard.contentBox.append(sampleRow);
        const insightsBox = new Gtk.Box({ orientation: Gtk.Orientation.VERTICAL, spacing: 12 });
        this.fillInsights(insightsBox, game);
        gameCard.contentBox.append(insightsBox);
        this.historyDetailPage.append(gameCard);

        const detailsCard = makeCard('Médias coletadas');
        const details = new Gtk.FlowBox({
            selection_mode: Gtk.SelectionMode.NONE,
            min_children_per_line: 1,
            max_children_per_line: 3,
            homogeneous: true,
            row_spacing: 10,
            column_spacing: 18,
        });
        const cells = new Map();
        metrics.forEach(([title, value, tooltip, level]) => {
            const cell = infoCell(title, value, tooltip, level);
            cells.set(title, cell.valueLabel);
            details.insert(cell, -1);
        });
        detailsCard.contentBox.append(details);
        this.historyDetailPage.append(detailsCard);

        this.detailRenderedName = name;
        this.detailWidgets = { lastSeen: lastSeenLabel, sampleCount, insights: insightsBox, cells };
    }
});

const application = new Adw.Application({
    application_id: APP_ID,
    flags: Gio.ApplicationFlags.DEFAULT_FLAGS,
});

application.connect('activate', app => {
    const window = new Dashboard(app);
    window.present();
});

application.run([]);
