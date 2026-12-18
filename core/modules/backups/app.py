#!/usr/bin/env python3
import contextlib
import ctypes
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DATA = Path("/data")
WORK = Path("/work")
STATE = Path("/state")
SETTINGS = STATE / "settings.json"
JOURNAL = STATE / "stopped.json"
DEFAULTS = {"enabled": False, "time": "03:00", "timezone": "Europe/Moscow", "keep": 30}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
SNAPSHOT = re.compile(r"[0-9a-f]{8,64}\Z")
task_lock = threading.Lock()
task = {"running": False, "message": "Операций пока не было"}


def command(*args, cwd=None):
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True)
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(f"{args[0]} завершился с кодом {result.returncode}: {detail}")
    return result.stdout


def save_json(path, value):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(value, file, ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp, path)
        directory = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def settings():
    if not SETTINGS.exists():
        return dict(DEFAULTS)
    with SETTINGS.open(encoding="utf-8") as file:
        value = json.load(file)
    validate_settings(value)
    return value


def validate_settings(value):
    if not isinstance(value, dict) or set(value) != set(DEFAULTS):
        raise ValueError("Неверный набор настроек")
    if type(value["enabled"]) is not bool:
        raise ValueError("Неверный признак расписания")
    if not isinstance(value["time"], str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value["time"]):
        raise ValueError("Время должно быть в формате ЧЧ:ММ")
    if not isinstance(value["timezone"], str):
        raise ValueError("Неверный часовой пояс")
    try:
        ZoneInfo(value["timezone"])
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Неизвестный часовой пояс") from None
    if type(value["keep"]) is not int or not 1 <= value["keep"] <= 10000:
        raise ValueError("Число снимков должно быть от 1 до 10000")


def validate_name(name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError("Недопустимое имя модуля")
    return name


def module_path(name):
    validate_name(name)
    path = DATA / name
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Папка модуля не найдена или является симлинком")
    return path


def modules():
    names = []
    for path in DATA.iterdir():
        if not path.is_dir() or path.name.startswith(".backups-restore-"):
            continue
        if path.is_symlink() or not NAME.fullmatch(path.name):
            raise ValueError(f"Недопустимая папка модуля: {path.name}")
        names.append(path.name)
    return sorted(names)


@contextlib.contextmanager
def operation_lock():
    with (STATE / "operation.lock").open("a") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Другая операция уже выполняется") from None
        yield


def inspect_containers():
    ids = command("docker", "ps", "-aq").split()
    if not ids:
        raise RuntimeError("Не найден контейнер модуля бэкапов")
    return json.loads(command("docker", "inspect", *ids))


def writer_containers(name):
    containers = inspect_containers()
    own_id = os.environ["HOSTNAME"]
    own = next((c for c in containers if c["Id"].startswith(own_id)), None)
    if own is None:
        raise RuntimeError("Не удалось определить контейнер бэкапов")
    data_mounts = [m for m in own["Mounts"] if m["Destination"] == "/data" and m["Type"] == "bind"]
    if len(data_mounts) != 1:
        raise RuntimeError("Не удалось определить путь DATA_DIR на хосте")
    source = os.path.normpath(os.path.join(data_mounts[0]["Source"], name))
    writers = []
    for container in containers:
        if container["Id"] == own["Id"] or not container["State"]["Running"]:
            continue
        for mount in container["Mounts"]:
            if mount["Type"] != "bind" or not mount["RW"]:
                continue
            mounted = os.path.normpath(mount["Source"])
            if os.path.commonpath((source, mounted)) in (source, mounted):
                writers.append(container["Id"])
                break
    return writers


def recover_services():
    if not JOURNAL.exists():
        return
    with JOURNAL.open(encoding="utf-8") as file:
        ids = json.load(file)
    if not isinstance(ids, list) or not all(isinstance(item, str) and re.fullmatch(r"[0-9a-f]{64}", item) for item in ids):
        raise RuntimeError("Повреждён журнал остановленных контейнеров")
    if ids:
        command("docker", "start", *ids)
    JOURNAL.unlink()


@contextlib.contextmanager
def stopped_writers(name):
    recover_services()
    ids = writer_containers(name)
    save_json(JOURNAL, ids)
    try:
        for container_id in ids:
            command("docker", "stop", "--time", "30", container_id)
            state = json.loads(command("docker", "inspect", container_id))[0]["State"]
            if state["ExitCode"] == 137:
                raise RuntimeError(f"Контейнер {container_id[:12]} принудительно остановлен; снимок отменён")
        yield
    except BaseException as error:
        try:
            recover_services()
        except Exception as recovery_error:
            raise RuntimeError(f"{error}; не удалось запустить контейнеры: {recovery_error}") from error
        raise
    else:
        recover_services()


def restic(*args, cwd=None):
    return command("restic", *args, cwd=cwd)


def snapshots():
    items = json.loads(restic("snapshots", "--json"))
    result = []
    for item in items:
        tags = [tag[7:] for tag in item.get("tags", []) if tag.startswith("module:")]
        if len(tags) == 1 and NAME.fullmatch(tags[0]):
            result.append({"module": tags[0], "id": item["id"], "time": item["time"]})
    return sorted(result, key=lambda item: item["time"], reverse=True)


def backup(name, keep):
    source = module_path(name)
    staged = WORK / name
    if staged.exists():
        shutil.rmtree(staged)
    try:
        pending_tag = f"pending:{name}"
        pending = json.loads(restic("snapshots", "--json", "--host", "sd5th-me", "--tag", pending_tag))
        if pending:
            restic("forget", "--prune", *(item["id"] for item in pending))
        with stopped_writers(name):
            command("cp", "-a", "--reflink=auto", "--", str(source), str(staged))
        output = restic("backup", "--json", "--host", "sd5th-me", "--tag", pending_tag, name, cwd=WORK)
        summaries = [item for line in output.splitlines()
                     if (item := json.loads(line)).get("message_type") == "summary"]
        if len(summaries) != 1 or not SNAPSHOT.fullmatch(summaries[0].get("snapshot_id", "")):
            raise RuntimeError("Restic не вернул ID созданного снимка")
        restic("tag", "--set", f"module:{name}", summaries[0]["snapshot_id"])
        restic("forget", "--prune", "--tag", f"module:{name}", "--host", "sd5th-me",
               "--group-by", "host,paths,tags", "--keep-last", str(keep))
    finally:
        if staged.exists():
            shutil.rmtree(staged)


def find_snapshot(name, snapshot):
    validate_name(name)
    if not isinstance(snapshot, str) or not SNAPSHOT.fullmatch(snapshot):
        raise ValueError("Недопустимый ID снимка")
    matches = [item for item in snapshots() if item["module"] == name and item["id"].startswith(snapshot)]
    if len(matches) != 1:
        raise ValueError("Снимок модуля не найден или ID неоднозначен")
    return matches[0]["id"]


def delete_snapshot(name, snapshot):
    restic("forget", "--prune", find_snapshot(name, snapshot))


def snapshot_contents(name, snapshot):
    output = restic("ls", "--json", find_snapshot(name, snapshot))
    return [item["path"] for line in output.splitlines()
            if (item := json.loads(line)).get("struct_type") == "node"]


def rename_directory(left, right, flags):
    libc = ctypes.CDLL(None, use_errno=True)
    renameat2 = libc.renameat2
    renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    renameat2.restype = ctypes.c_int
    if renameat2(-100, os.fsencode(left), -100, os.fsencode(right), flags):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def restore(name, snapshot):
    validate_name(name)
    original = DATA / name
    if original.is_symlink() or (original.exists() and not original.is_dir()):
        raise ValueError("Путь модуля не является обычной папкой")
    snapshot_id = find_snapshot(name, snapshot)
    staging = Path(tempfile.mkdtemp(prefix=".backups-restore-", dir=DATA))
    exchanged = False
    complete = False
    try:
        restic("restore", snapshot_id, "--target", str(staging), "--verify")
        restored = staging / name
        if restored.is_symlink() or not restored.is_dir():
            raise RuntimeError("Снимок не содержит ожидаемую папку модуля")
        with stopped_writers(name):
            if original.exists():
                rename_directory(original, restored, 2)
                exchanged = True
            else:
                rename_directory(restored, original, 1)
        complete = True
    finally:
        if complete or not exchanged:
            shutil.rmtree(staging)
        else:
            print(f"Предыдущие данные сохранены в {staging}", file=sys.stderr, flush=True)


def run_task(label, action):
    with task_lock:
        if task["running"]:
            raise RuntimeError("Другая операция уже выполняется")
        task.update(running=True, message=label)

    def worker():
        try:
            with operation_lock():
                recover_services()
                action()
            message = f"{label}: выполнено"
        except Exception as error:
            message = f"{label}: ошибка: {error}"
            print(message, file=sys.stderr, flush=True)
        with task_lock:
            task.update(running=False, message=message)

    threading.Thread(target=worker, daemon=True).start()


def scheduled_loop():
    while True:
        try:
            config = settings()
            now = dt.datetime.now(ZoneInfo(config["timezone"]))
            marker = STATE / "last-scheduled"
            date = now.date().isoformat()
            previous = marker.read_text(encoding="utf-8").strip() if marker.exists() else ""
            if config["enabled"] and now.strftime("%H:%M") == config["time"] and previous != date:
                def scheduled():
                    for name in modules():
                        backup(name, config["keep"])

                run_task("Автоматический бэкап", scheduled)
                marker.write_text(date, encoding="utf-8")
        except Exception as error:
            print(f"Ошибка планировщика: {error}", file=sys.stderr, flush=True)
        time.sleep(30)


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, value, content_type="application/json; charset=utf-8"):
        data = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        try:
            url = urllib.parse.urlsplit(self.path)
            if self.path == "/":
                self.respond(200, Path(__file__).with_name("index.html").read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/api/state":
                with task_lock:
                    current_task = dict(task)
                self.respond(200, {"modules": modules(), "settings": settings(), "task": current_task})
            elif self.path == "/api/snapshots":
                self.respond(200, {"snapshots": snapshots()})
            elif url.path == "/api/contents":
                query = urllib.parse.parse_qs(url.query)
                name = query.get("module", [""])[0]
                snapshot = query.get("snapshot", [""])[0]
                self.respond(200, {"paths": snapshot_contents(name, snapshot)})
            else:
                self.respond(404, {"error": "Не найдено"})
        except ValueError as error:
            self.respond(400, {"error": str(error)})
        except Exception as error:
            self.respond(500, {"error": str(error)})

    def do_POST(self):
        try:
            if self.headers.get("Origin") != "https://backups.sd5th.me":
                raise ValueError("Недопустимый источник запроса")
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Ожидается JSON")
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                raise ValueError("Недопустимый размер запроса")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Ожидается объект JSON")
            if self.path == "/api/settings":
                validate_settings(data)
                save_json(SETTINGS, data)
            elif self.path == "/api/backup":
                name = data.get("module")
                module_path(name)
                keep = settings()["keep"]
                run_task(f"Бэкап {name}", lambda: backup(name, keep))
            elif self.path == "/api/delete":
                name, snapshot = data.get("module"), data.get("snapshot")
                run_task(f"Удаление {name}", lambda: delete_snapshot(name, snapshot))
            else:
                self.respond(404, {"error": "Не найдено"})
                return
            self.respond(200, {"ok": True})
        except (ValueError, json.JSONDecodeError) as error:
            self.respond(400, {"error": str(error)})
        except Exception as error:
            self.respond(500, {"error": str(error)})


def configure_repository():
    endpoint = os.environ["BACKUPS_S3_ENDPOINT"].rstrip("/")
    bucket = os.environ["BACKUPS_S3_BUCKET"]
    prefix = os.environ.get("BACKUPS_S3_PREFIX", "").strip("/")
    url = urllib.parse.urlsplit(endpoint)
    if url.scheme != "https" or not url.netloc or url.username or url.password or url.path or url.query or url.fragment:
        raise ValueError("BACKUPS_S3_ENDPOINT должен быть HTTPS endpoint без пути")
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket):
        raise ValueError("Укажите BACKUPS_S3_BUCKET")
    if not re.fullmatch(r"[A-Za-z0-9._/-]*", prefix) or ".." in prefix.split("/"):
        raise ValueError("Недопустимый BACKUPS_S3_PREFIX")
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "RESTIC_PASSWORD"):
        if not os.environ.get(key) or os.environ[key] in ("FROM_INFISICAL", "CHANGE_ME"):
            raise ValueError(f"Не задан {key}")
    os.environ["RESTIC_REPOSITORY"] = f"s3:{endpoint}/{bucket}" + (f"/{prefix}" if prefix else "")


def main():
    configure_repository()
    STATE.mkdir(exist_ok=True)
    WORK.mkdir(exist_ok=True)
    if len(sys.argv) == 2 and sys.argv[1] == "serve":
        with operation_lock():
            recover_services()
        threading.Thread(target=scheduled_loop, daemon=True).start()
        ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
    elif len(sys.argv) == 2 and sys.argv[1] == "init":
        with operation_lock():
            restic("init")
    elif len(sys.argv) == 5 and sys.argv[1] == "restore" and sys.argv[4] == "--confirm":
        with operation_lock():
            recover_services()
            restore(sys.argv[2], sys.argv[3])
    else:
        raise ValueError("Использование: app.py serve | init | restore MODULE SNAPSHOT --confirm")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Ошибка: {error}", file=sys.stderr, flush=True)
        sys.exit(1)
