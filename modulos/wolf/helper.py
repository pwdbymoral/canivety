#!/usr/bin/python3
"""Narrow root helper for the local Wolf dashboard."""

import json
import subprocess
import sys


MAX_REQUEST_BYTES = 4096
MAX_API_RESPONSE_BYTES = 1_048_576
WOLF_API_SOCKET = "/run/wolf/wolf.sock"


def run(args, timeout=15):
    try:
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, str(error)


def result_for_command(args, timeout=15):
    result = run(args, timeout)
    if isinstance(result, tuple):
        return False, result[1]
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or f"Comando terminou com código {result.returncode}."
        return False, detail
    return True, result.stdout.strip()


def get_status():
    result = run(["/usr/bin/systemctl", "is-active", "wolf.service"])
    if isinstance(result, tuple):
        return {"ok": False, "error": result[1]}
    state = result.stdout.strip() or "unknown"
    if state not in {"active", "inactive", "failed", "activating", "deactivating", "reloading"}:
        state = "unknown"
    return {"ok": True, "data": {"state": state}}


def control_service(action):
    ok, detail = result_for_command(["/usr/bin/systemctl", action, "wolf.service"])
    if not ok:
        return {"ok": False, "error": detail}
    return {"ok": True, "data": {"message": detail}}


def recent_logs(unit_args, priority):
    args = [
        "/usr/bin/journalctl",
        *unit_args,
        "--since=1 hour ago",
        f"--priority={priority}",
        "--no-pager",
        "--output=short-iso",
        "--lines=30",
    ]
    ok, detail = result_for_command(args)
    return detail if ok else f"Indisponível: {detail}"


def get_logs():
    return {
        "ok": True,
        "data": {
            "wolf": recent_logs(["--unit=wolf.service"], "warning"),
            "kernel": recent_logs(["--dmesg"], "err"),
        },
    }


def bounded_text(value, limit=120):
    if not isinstance(value, str):
        return ""
    return "".join(char for char in value[:limit] if char.isprintable())


def bounded_number(value, maximum):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value < 0 or value > maximum:
        return None
    return value


def get_sessions():
    result = run([
        "/usr/bin/curl",
        "--silent",
        "--show-error",
        "--fail",
        "--max-time", "3",
        "--unix-socket", WOLF_API_SOCKET,
        "http://localhost/api/v1/sessions",
    ], timeout=5)
    if isinstance(result, tuple):
        return {"ok": False, "error": result[1]}
    if result.returncode != 0:
        detail = result.stderr.strip() or "A API local do Wolf não respondeu."
        return {"ok": False, "error": detail}
    if len(result.stdout.encode("utf-8")) > MAX_API_RESPONSE_BYTES:
        return {"ok": False, "error": "Resposta da API do Wolf excede o limite."}

    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        return {"ok": False, "error": f"Resposta JSON inválida da API do Wolf: {error}"}
    if not isinstance(payload, dict) or payload.get("success") is not True:
        return {"ok": False, "error": "A API do Wolf retornou uma resposta inválida."}

    source = payload.get("sessions")
    if not isinstance(source, list):
        return {"ok": False, "error": "A lista de sessões do Wolf está inválida."}

    sessions = []
    for item in source:
        if not isinstance(item, dict):
            continue
        sessions.append({
            "app_id": bounded_text(item.get("app_id")) or "Aplicativo",
            "client_id": bounded_text(item.get("client_id")) or "Cliente",
            "video_width": bounded_number(item.get("video_width"), 16384),
            "video_height": bounded_number(item.get("video_height"), 16384),
            "video_refresh_rate": bounded_number(item.get("video_refresh_rate"), 1000),
        })
    return {"ok": True, "data": {"sessions": sessions}}


def handle(request):
    op = request.get("op")
    if op == "get_status":
        return get_status()
    if op == "get_logs":
        return get_logs()
    if op == "get_sessions":
        return get_sessions()
    if op == "start":
        return control_service("start")
    if op == "stop":
        return control_service("stop")
    return {"ok": False, "error": "Operação não permitida."}


def main():
    for line in sys.stdin.buffer:
        request_id = None
        if len(line) > MAX_REQUEST_BYTES:
            response = {"ok": False, "error": "Requisição excede o limite."}
        else:
            try:
                request = json.loads(line)
                if not isinstance(request, dict):
                    raise ValueError("A requisição precisa ser um objeto JSON.")
                request_id = request.get("id")
                response = handle(request)
            except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
                response = {"ok": False, "error": str(error)}
        response["id"] = request_id
        sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
