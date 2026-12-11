# Pico W 学生証受付｜チーム配布用

学生証をかざすと、Pico WがカードIDをUSBでPCに送ります。PCが登録表を参照し、**読取日時（日本時間）・学科・学籍番号・氏名**をブラウザーのフォームに表示します。メール送信を有効にすると、その4項目を指定した宛先へ送って、カード1枚分の処理を完了します。

## まず画面だけ試す

ZIPを展開し、ターミナルで `README.md` と同じフォルダを開きます。Python 3で次を実行し、ブラウザーで `http://127.0.0.1:8765/` を開くと、デモ学生の4項目が表示されます。デモモードはPico W・追加ライブラリ・メール設定なしで試せます。終了は `Ctrl+C` です。

```text
python pc_app.py --demo
```

Windowsで `python` が使えない場合は `py`、Macでは `python3` に読み替えてください。以降の手順でも同じです。デモは同梱のサンプル登録表を使うので、実際のカードを登録する前に試してください。

## 1. 機材を準備して配線する

用意するものは、Raspberry Pi Pico W、RC522（MFRC522）リーダー、付属のテスト用カード、ジャンパー線、データ通信対応のMicro USBケーブル、PCです。ジャンパー線をつなげるように、Pico Wのピンヘッダーも確認します。

PCとのUSB接続を外してから、次のとおり配線します。

| RC522 | Pico W | 物理ピン番号 |
| --- | --- | --- |
| 3.3V | 3V3(OUT) | 36 |
| GND | GND | 23など |
| SDA / SS | GP17 | 22 |
| SCK | GP18 | 24 |
| MOSI | GP19 | 25 |
| MISO | GP16 | 21 |
| RST | GP20 | 26 |
| IRQ | 接続不要 | |

RC522の `SDA` は、このSPI配線では `SS` として使います。 [Raspberry Pi公式ピン配置](https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html#pin-functions)

## 2. Pico Wでカードの読み取りを試す

1. Arduino IDEにArduino-Picoを追加し、ボードで **Raspberry Pi Pico W** を選びます。ライブラリマネージャーで **MFRC522（Miguel Balboa）** をインストールします。 [Arduino-Picoの導入手順](https://arduino-pico.readthedocs.io/en/stable/install.html)
2. `pico_rfid/pico_rfid.ino`を開いて書き込みます。初回はPico Wの **BOOTSEL** を押しながらUSBでPCにつなぎます。
3. Arduino IDEのシリアルモニターを開き、まず付属カード、次に学生証をかざします。`UID:01:02:03:04`のように表示されたら読み取り成功です。実際に出た値を控えます。付属カードだけ読める場合は、学生証の規格を確認します。RC522はISO/IEC 14443 Type A対応です。 [NXPの仕様書](https://www.nxp.com/docs/en/data-sheet/MFRC522.pdf)
4. `students.json` の外側のキーを、控えたカードIDに置き換えます。`UID:` の後の部分を使います。学籍番号は先頭の0を残せるよう、引用符で囲みます。班内のデモでは仮の学生情報を使ってください。
5. シリアルモニターを閉じます。次の手順ではPCの受付プログラムが同じポートを使います。

```json
{
  "01:02:03:04": {
    "department": "情報システム学科",
    "student_id": "0001",
    "name": "デモ学生A"
  }
}
```

## 3. PCで実機からフォームを入力する

展開したフォルダで、次を順に実行します。

```text
python -m pip install -r requirements.txt
python -m serial.tools.list_ports
python pc_app.py --port COM3
```

`COM3` は実際に表示されたポートに置き換えます。Macなら通常は `/dev/cu.usbmodem...` の形式です。`http://127.0.0.1:8765/` を開いて登録済みのカードをかざすと、4項目が表示されます。この起動方法はメール送信前の確認用です。

## 4. メールを送る

班で使う**送信元アカウント・SMTPの認証情報・学校の宛先メールアドレス**を用意します。はじめは自分たちで確認できるテスト宛先を使います。

送信元がGmailの場合は、Googleアカウントで2段階認証を有効にしてアプリパスワードを発行します。学校・組織アカウントで発行できない場合は、学校が指定する送信手段と設定を確認します。 [Googleのアプリパスワード手順](https://support.google.com/accounts/answer/185833?hl=ja)

`COM3`、`sender@example.com`、`recipient@example.com` を実際の設定に変えて実行します。

```text
python pc_app.py --port COM3 --send --smtp-user sender@example.com --to recipient@example.com
```

起動時にSMTP用のパスワードを入力します。入力は画面に表示されず、ファイルにも保存されません。フォーム画面を開いてカードをかざし、4項目がメール本文に入って届くことを受信箱で確認します。

初期設定は `smtp.gmail.com:465`（SSL/TLS）です。学校指定のSMTPでパスワード認証を使える場合は `--smtp-host`、`--smtp-port` を指定します。STARTTLSを使う指定なら `--starttls` を追加します。SMTPユーザー名に送信元アドレスを使う構成です。

## デモ当日の確認

- 登録済みカードを1回かざすと、4項目が正しく表示され、テスト宛先に1通届く。
- カードをかざし続けても連続して送信されない。同じカードを再テストするときは1秒ほど離してからかざす。
- 未登録カードでは「未登録のカードです」と表示され、メールは送信されない。
- 送信結果を確認できない場合は、受信箱とPC画面を確認してから再度かざす。

フォームの表示とメール本文は模擬データで確認済みです。Pico W実機での読み取りと、班で使う送信元からのメール到着は上の手順で確認してください。

## 同梱ファイル

| ファイル | 内容 |
| --- | --- |
| `README.md` | 配線・起動・メール設定・確認手順 |
| `pico_rfid/pico_rfid.ino` | Pico Wに書き込むカード読み取りコード |
| `pc_app.py` | カード照合、フォーム入力、メール送信 |
| `form.html` | ブラウザーに表示する受付画面 |
| `students.json` | カードIDと学生情報の対応表（サンプル） |
| `requirements.txt` | PC用の追加ライブラリの一覧 |
