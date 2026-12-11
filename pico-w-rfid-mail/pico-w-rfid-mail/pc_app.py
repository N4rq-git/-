import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from getpass import getpass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import smtplib
import ssl
import threading


BASE_DIR = Path(__file__).resolve().parent
JST = timezone(timedelta(hours=9), "JST")
DEMO_UID = "01:02:03:04"
LABELS = {
    "timestamp": "読取日時（日本時間）",
    "department": "学科",
    "student_id": "学籍番号",
    "name": "氏名",
}


def normalize_uid(value):
    compact = re.sub(r"[\s:-]", "", value).upper()
    if len(compact) not in (8, 14, 20) or not re.fullmatch(r"[0-9A-F]+", compact):
        raise ValueError("カードIDは4・7・10バイトの16進数で指定してください。")
    return ":".join(compact[i:i + 2] for i in range(0, len(compact), 2))


def load_students(path):
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict):
        raise ValueError("students.jsonの先頭はカードIDをキーにした辞書にしてください。")
    students = {}
    for key, value in raw.items():
        uid = normalize_uid(key)
        if uid in students:
            raise ValueError(f"カードIDが重複しています: {uid}")
        fields = ("department", "student_id", "name")
        if not isinstance(value, dict) or any(
            not isinstance(value.get(field), str) or not value[field].strip()
            for field in fields
        ):
            raise ValueError(f"{uid} の学科・学籍番号・氏名を文字列で設定してください。")
        students[uid] = {field: value[field].strip() for field in fields}
    return students


@dataclass(frozen=True)
class MailSettings:
    host: str
    port: int
    use_starttls: bool
    sender: str
    recipient: str
    password: str


def send_email(settings, record):
    message = EmailMessage()
    message["From"] = settings.sender
    message["To"] = settings.recipient
    message["Subject"] = "学生証読み取り記録"
    message["Date"] = format_datetime(datetime.now(JST))
    message["Message-ID"] = make_msgid(domain=settings.sender.rsplit("@", 1)[1])
    message.set_content("\n".join(f"{label}：{record[field]}" for field, label in LABELS.items()))

    tls = ssl.create_default_context()
    if settings.use_starttls:
        connection = smtplib.SMTP(settings.host, settings.port, timeout=10)
    else:
        connection = smtplib.SMTP_SSL(settings.host, settings.port, timeout=10, context=tls)

    try:
        if settings.use_starttls:
            connection.starttls(context=tls)
        connection.login(settings.sender, settings.password)
        connection.send_message(message)
    finally:
        # A connection closing after DATA was accepted must not turn success into failure.
        connection.close()


class Reception:
    def __init__(self, students, mail):
        self.students = students
        self.mail = mail
        self.lock = threading.Lock()
        self.update("waiting", "学生証をかざしてください。")

    def update(self, status, message, record=None):
        with self.lock:
            self.state = {"status": status, "message": message, "record": record}

    def snapshot(self):
        with self.lock:
            return self.state

    def accept(self, uid, received_at):
        print(f"カードID {uid}", flush=True)
        if uid not in self.students:
            self.update("unknown", "未登録のカードです。")
            return

        record = {"timestamp": received_at.strftime("%Y-%m-%d %H:%M:%S"), **self.students[uid]}
        if self.mail is None:
            self.update("test", "4項目を生成しました。メール送信はテストモードです。", record)
            return

        self.update("sending", "メールを送信しています。", record)
        try:
            send_email(self.mail, record)
        except smtplib.SMTPAuthenticationError:
            self.update("error", "メール認証に失敗しました。送信元と認証設定を確認してください。", record)
        except (smtplib.SMTPException, OSError, ValueError) as error:
            print(f"メール送信を確認できませんでした: {type(error).__name__}", flush=True)
            self.update("error", "メール送信を確認できませんでした。受信箱と接続設定を確認してください。", record)
        else:
            self.update("sent", "メールサーバーが送信を受け付けました。", record)


def start_ui(reception, port):
    form = (BASE_DIR / "form.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                self.send_error(400)
                return

            if self.path == "/":
                mime, data = "text/html", form
            elif self.path == "/state":
                mime = "application/json"
                data = json.dumps(reception.snapshot(), ensure_ascii=False).encode("utf-8")
            else:
                self.send_error(404)
                return

            self.send_response(200)
            self.send_header("Content-Type", f"{mime}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def read_cards(device, reception):
    while True:
        line = device.readline()
        if not line.endswith(b"\n"):
            continue
        if line.strip() == b"READER_ERROR":
            reception.update("error", "RFIDリーダーを確認できません。配線と電源を確認してください。")
        elif line.startswith(b"UID:"):
            try:
                uid = normalize_uid(line[4:].decode("ascii").strip())
            except ValueError:
                continue
            reception.accept(uid, datetime.now(JST))


def main():
    parser = argparse.ArgumentParser(description="Pico Wの学生証読み取りとメール送信")
    parser.add_argument("--port", help="Pico Wのシリアルポート（COM3など）")
    parser.add_argument("--demo", action="store_true", help="仮想カード1枚で表示をテスト")
    parser.add_argument("--ui-port", type=int, default=8765, help="PC画面のポート番号")
    parser.add_argument("--send", action="store_true", help="メールを実際に送信")
    parser.add_argument("--smtp-user", help="送信元メールアドレス兼SMTPユーザー名")
    parser.add_argument("--to", help="受信先メールアドレス（1件）")
    parser.add_argument("--smtp-host", default="smtp.gmail.com")
    parser.add_argument("--smtp-port", type=int)
    parser.add_argument("--starttls", action="store_true", help="SMTPでSTARTTLSを使用")
    args = parser.parse_args()

    if bool(args.port) == args.demo:
        parser.error("--port または --demo のどちらか一方を指定してください。")
    if args.demo and args.send:
        parser.error("--demo ではメール送信を有効にできません。")

    mail = None
    if args.send:
        for address in (args.smtp_user, args.to):
            if not address or not re.fullmatch(r"[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+", address):
                parser.error("--smtp-user と --to にメールアドレスを1件ずつ指定してください。")
        password = getpass("SMTP用のパスワード: ")
        if not password:
            parser.error("SMTP用のパスワードが空です。")
        if args.smtp_host.lower() == "smtp.gmail.com":
            password = password.replace(" ", "")
        port = args.smtp_port or (587 if args.starttls else 465)
        mail = MailSettings(args.smtp_host, port, args.starttls, args.smtp_user, args.to, password)

    try:
        students = load_students(BASE_DIR / "students.json")
        reception = Reception(students, mail)
        if args.demo:
            reception.accept(DEMO_UID, datetime.now(JST))
        else:
            try:
                import serial
            except ImportError:
                parser.exit(1, "pySerialをインストールしてください: python -m pip install -r requirements.txt\n")

        server = start_ui(reception, args.ui_port)
        print(f"フォーム画面: http://127.0.0.1:{server.server_port}/（Ctrl+Cで終了）", flush=True)
        try:
            if args.demo:
                threading.Event().wait()
            else:
                with serial.Serial(args.port, 115200, timeout=0.5) as device:
                    read_cards(device, reception)
        finally:
            server.shutdown()
            server.server_close()
    except KeyboardInterrupt:
        print("終了しました。")
    except (OSError, ValueError) as error:
        parser.exit(1, f"起動または接続に失敗しました: {error}\n")


if __name__ == "__main__":
    main()
