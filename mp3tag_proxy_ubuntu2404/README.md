# Beatport + Bandcamp + SoundCloud + Traxsource Helper for Mp3tag — Ubuntu 24.04.5 LTS

移植版 **1.2.0-ubuntu.6（Traxsource Firefox 連携）**（2026-12-08）／元版 v1.2.0（crackbit、2026-12-06）

Ubuntu のデスクトップで Wine を通して Windows 版 Mp3tag を使用するための移植版です。Beatport のリリース・トラック・ジャケット画像などの情報を取得し、Mp3tag のタグソースとして利用します。Linux ネイティブの Mp3tag が必要なわけではありません。

```
Windows Mp3tag (Wine)
      | HTTP: 127.0.0.1:9787
      v
Beatport Helper (Ubuntu / Python 3.12)
      | HTTPS: api.beatport.com/v4
      v
Beatport catalog API

The same local service also reads public Bandcamp, SoundCloud and Traxsource metadata.
```

**検証状況:** Debian 13 / Python 3.13 のオフラインテスト103件と Chromium の模擬 DOM 8ケース成功。Beatport、Bandcamp、SoundCloud は前版までにユーザーの Ubuntu/Wine/Mp3tag 環境で動作確認済みです。Traxsource はユーザー環境で Python の直接取得が HTTP 403、Firefox の検索ページは正常表示と報告されています。本版では Firefox で利用者が開いた公開カタログページの許可された情報をボタン操作で取り込めます。オンライン403の解除ではありません。未署名の Firefox アドオンは一時読み込みが必要です。Firefox 実機・実サイト DOM・Mp3tag GUI は未検証です。詳しくは [TRAXSOURCE-FIREFOX.md](TRAXSOURCE-FIREFOX.md)。従来のファイル取り込みは [TRAXSOURCE-403.md](TRAXSOURCE-403.md)。

## 既存の Beatport・Bandcamp 統合版から更新する場合（推奨）

**再ログインやアンインストールは不要です。** Mp3tag を終了し、新しい ZIP を別フォルダに展開して実行します。

```bash
cd ~/Downloads
unzip Beatport-Helper-Ubuntu-24.04-traxsource-firefox.zip -d mp3tag-traxsource-firefox
cd mp3tag-traxsource-firefox/Beatport-Helper-Ubuntu-24.04
bash install.sh --skip-login
```

保存済みのポート、Sources の実パス、Beatport の認証情報を引き継ぎます。同じポートの登録済みタグソースは維持し、新規ソースを追加します。変更が必要な同名ソースはバックアップします。sudo は不要です。

```bash
# Sources を明示する場合（Wine のユーザー名が異なる場合は変更）
bash install.sh --skip-login --sources-dir "$HOME/.wine64/drive_c/users/$USER/AppData/Roaming/Mp3tag/data/sources"
```

Bandcamp は **[BANDCAMP.md](BANDCAMP.md)**、SoundCloud と Traxsource は **[SOUNDCLOUD-TRAXSOURCE.md](SOUNDCLOUD-TRAXSOURCE.md)** を参照してください。Windows 専用プロキシは必要ありません。

## 1. 必要なもの

- Ubuntu 24.04.5 LTS Desktop（通常のデスクトップログインセッション）
- Wine 上で動作する Windows 版 Mp3tag **3.33 以降**（SoundCloud の添付ソースの最小バージョン。その他は 3.26 以降）。現在利用している Mp3tag が動いていれば Wine を入れ直す必要はありません。Wine のバージョンによっては Mp3tag の起動・通信に問題が出るため、必要に応じて Wine を更新してください。
- Python 3.12（Ubuntu 24.04 標準の `/usr/bin/python3`）
- systemd のユーザーセッション、Secret Service（GNOME Keyring など）、Beatport アカウント、インターネット接続

Ubuntu のターミナルで依存パッケージを入れます。pip、仮想環境、独自 CA、Wine の証明書登録は不要です。

```bash
sudo apt update
sudo apt install python3 ca-certificates libsecret-tools gnome-keyring curl unzip
```

まだ Mp3tag がない場合は、[Mp3tag 公式サイト](https://www.mp3tag.de/en/download.html)から Windows 版を取得し、Wine でセットアップしてください。Wine の導入については [WineHQ の Ubuntu 向けガイド](https://gitlab.winehq.org/wine/wine/-/wikis/Ubuntu)を参照してください。Wine のインストールや Wine prefix の作成・変更はこのヘルパーのインストーラーでは行いません。

Mp3tag は一度起動して設定フォルダを作成し、完全に終了してください。標準の Wine 以外（Bottles、PlayOnLinux 等）のネットワーク分離された環境では、Ubuntu ホストの 127.0.0.1 にアクセスできることが必要です。

## 2. インストール

ダウンロードした ZIP を展開します。例（Downloads に保存した場合）:

```bash
cd ~/Downloads
unzip Beatport-Helper-Ubuntu-24.04-bandcamp.zip
cd Beatport-Helper-Ubuntu-24.04
bash install.sh
```

**`sudo bash install.sh` は実行しないでください。** Mp3tag を利用する本人の Linux ユーザーで実行します。

初回は Beatport のユーザー名またはメールアドレス、パスワードを入力してください。直接ログインが HTTP 403 で拒否される場合は、下記のトークン認証を利用できます。パスワードの入力は表示されません。Beatport のログインが成功してからパスワードとトークンを Secret Service に保存します。キーリングの解除を求められた場合は自分のデスクトップキーリングを解除します。インストール完了後、Mp3tag を再起動してください。

### 標準 Wine prefix（自動検出）

既定では `$WINEPREFIX` が設定されていればその prefix、なければ `~/.wine` を検索し、以下の Windows 版 Mp3tag の設定ディレクトリを検出します。

```
~/.wine/drive_c/users/<Wineユーザー>/AppData/Roaming/Mp3tag/data/sources
```

Wine ユーザー名は自動検出します。複数の候補がある場合には勝手に選択せず停止します。

### 独自の Wine prefix

例: `~/.mp3tag` に Mp3tag がインストールされている場合。

```bash
bash install.sh --wine-prefix "$HOME/.mp3tag"
```

### ポータブル版または手動指定

Mp3tag の **File > Open configuration folder**（ファイル > 設定フォルダを開く）を使って設定の場所を確認します。そのフォルダ内の `data/sources` の **Linux 側のパス**を指定してください。シンボリックリンク（エイリアス）も指定できます。例:

```bash
bash install.sh --sources-dir "$HOME/Apps/Mp3tag/data/sources"
```

`data` フォルダは事前に存在する必要があります。`sources` がまだない場合は作成します。Windows の `C:\...` や `Z:\...` のパスをそのまま渡さないでください。`Z:\home\user\...` は Linux では `/home/user/...` です。

### `data/sources` をシンボリックリンクで管理している場合

`data` または `sources`、あるいは両方が別のディレクトリへのシンボリックリンクでもインストールできます。リンク先のフォルダ名は `data/sources` である必要はありません。

```bash
bash install.sh --sources-dir "$HOME/.wine64/drive_c/users/$USER/AppData/Roaming/Mp3tag/data/sources"
# Wine prefix を指定して自動検出することも可能
bash install.sh --wine-prefix "$HOME/.wine64"
```

Wine 側のユーザー名が Linux の `$USER` と異なる場合は実際の名前に置き換えてください。インストーラーはリンク自体を置き換えず、解決した実ディレクトリへタグソースを保存します。リンク先が存在しない場合やファイルを指している場合はエラーにします。

リンクを介した場合でも実ディレクトリのパスを `installation.json` に保存します。再インストール時は同じ実ディレクトリを指すリンクを利用でき、引数を省略しても登録済みの場所を再利用します。リンク先を変更した場合は、先にアンインストールしてから新しいリンク先にインストールしてください。アンインストールは登録された場所を対象とし、リンク自体や他のタグソースは削除しません。

4サイト統合版 1.2.0-ubuntu.6 は、前版のシンボリックリンク対応と認証修正を含みます。新しい Python モジュールもあるので、ZIP 全体を使って更新してください。

### ポートが競合する場合

```bash
bash install.sh --port 9800
```

環境変数 `BEATPORT_HELPER_PORT=9800 bash install.sh` も利用できます。45個（Beatport 18個、Bandcamp 9個、SoundCloud 5個、Traxsource 13個）のタグソース関連ファイルを同じポートにそろえて再生成するため、手動で書き換える必要はありません。既存インストールの更新時は以前のポート・Sources フォルダを引き継ぎます。別の Mp3tag 設定フォルダに移す場合は一度アンインストールしてください。

ログインだけ後から行いたい場合は `bash install.sh --skip-login` が使用できます。その場合 `/health` と Bandcamp・SoundCloud・Traxsource は認証なしで利用できますが、Beatport の検索には有効な認証情報が必要です。既存の認証情報を更新する場合は `bash install.sh --relogin` を使用します。

### HTTP 403 が発生する場合（トークン認証）

`Mp3tag sources:` にリンク先が表示された後、`Beatport login failed (HTTP 403)` が表示される場合、フォルダの検出は成功しており、Beatport 側の認証が拒否されています。原因は資格情報、APIのアクセス権限、認証仕様の変更などが考えられます。HTTP 403 だけでは原因を断定できません。

まず普段のブラウザで Beatport にログインできることを確認してください。API の利用は Beatport の許可・利用規約に従ってください。公式に利用を認められたカタログ API のアクセストークンをお持ちであれば、新しいインポート機能を利用できます。元のツールと同様に非公式の連携であり、API アクセスが許可されない場合にはこのヘルパーも検索できません。

```bash
# Wine prefix の例（環境に応じて変更してください）
bash install.sh --token-login --sources-dir "$HOME/.wine64/drive_c/users/$USER/AppData/Roaming/Mp3tag/data/sources"
```

1. [Beatport API Docs](https://api.beatport.com/v4/docs/) をブラウザで開き、通常のログイン・許可手順を行います。開発者ツールの Network タブを開いて認証時の通信を記録しておくと、自分に発行された API トークンのレスポンスを確認できます。
2. API Docs の認証に成功し、自分に利用が許可されたカタログ API トークンが発行されている場合は、`/v4/auth/o/token/` の成功レスポンス（JSON）を確認します。この方法は [beets-beatport4 の認証資料](https://github.com/Samik081/beets-beatport4#method-2-copy-token-from-the-browser) を参考にしています。API Docs の画面や認証機能が変更されている場合は、Beatport が案内する認証方法を利用してください。
3. ターミナルの `Local Beatport account label` に、キーリングで管理する自分のユーザー名またはメールアドレスを入力します。
4. `API token JSON (one line) or access_token (hidden)` に、一行の JSON を貼り付けます。複数行の JSON は入力しないでください。あるいは JSON の `access_token` の値だけ（引用符なし）を貼り付けます。後者の場合、続いて `refresh_token`（発行されていなければ空欄）と残り有効秒数（`expires_in` を参考に入力）を求められます。
5. `Token login OK. Catalog access verified` と表示されれば、カタログ検索によるトークンの検証とキーリングへの保存が成功しています。インストール完了後に Mp3tag を再起動してください。

**重要:** トークンやパスワードはチャット、メール、シェルコマンド、Git リポジトリに貼り付けないでください。端末の非表示入力欄にだけ入力してください。ブラウザの Cookie や Web セッションの秘密情報は不要です。トークン取得や検証が 401 / 403 で拒否される場合は、Beatport の API 利用権限を確認してください。アクセス制限を解除・回避する機能はありません。

Beatport から個別に許可された OAuth クライアント ID がある場合は、`--token-login --client-id YOUR_CLIENT_ID` を指定できます。クライアント ID は公開識別子であり、クライアントシークレットは入力しないでください。省略時は API Docs 用の公開クライアント ID を従来の方法で取得して更新に利用します。トークンの発行元と同じクライアント ID で、更新が許可されている必要があります。

従来の `bash install.sh` でも、直接のパスワードログインが HTTP 403 で拒否されたときはトークン認証に切り替えるか尋ねます。`--token-login` を指定すると最初からパスワードを要求しません。認証に失敗しても、既存のトークンとタグソースを上書きしません（トークン検証の失敗時）。

#### トークンを更新する

更新用トークンが有効で、発行元の API が更新を許可している場合は、自動更新を試みます。更新できない場合は再インポートしてください。トークン認証モードでは、失効後にパスワードによる再ログインを勝手に試みません。

```bash
H="$HOME/.local/share/beatport-helper/beatport_helper.py"
systemctl --user stop beatport-helper.socket beatport-helper.service
python3 "$H" login --token
systemctl --user start beatport-helper.socket
python3 "$H" test "Lane 8 Brightest Lights"
```

承認済みの別のクライアント ID を利用する場合、再インポート時にも `login --token --client-id YOUR_CLIENT_ID` を指定してください。

#### インストールだけ先に行う

```bash
bash install.sh --skip-login --sources-dir "$HOME/.wine64/drive_c/users/$USER/AppData/Roaming/Mp3tag/data/sources"
```

これでタグソースとサービスのセットアップはできますが、認証が完了するまで Beatport 検索は使えません。上記のトークン更新手順で認証を行ってください。

## 3. Mp3tag の使い方

楽曲を選択し、**Tag Sources（タグソース）> Beatport Helper** を開きます。

| メニュー | 用途 |
|---|---|
| RELEASE Search by Artist + Release | ARTIST/ALBUMARTIST と ALBUM でリリース検索 |
| RELEASE Search by Artist + Title | ARTIST と TITLE でリリース検索 |
| RELEASE Search by Release | ALBUM でリリース検索 |
| RELEASE Search by Artist | アーティスト名でリリース検索 |
| RELEASE Search by Filename | ファイル名でリリース検索 |
| RELEASE Search by Directory | フォルダ名でリリース検索 |
| TRACK Search by Artist + Title | アーティスト名と曲名で単曲検索 |
| TRACK Search by Title | 曲名で単曲検索 |
| TRACK Search by Filename | ファイル名で単曲検索 |
| RELEASE Direct by Beatport Release ID | BEATPORT_RELEASE_ID からリリース取得 |
| TRACK Direct by Beatport Track ID | BEATPORT_TRACK_ID から単曲取得 |
| RELEASE or TRACK Direct by Beatport URL | Beatport のリリース/曲 URL から取得（WWW または検索欄） |
| ARTWORK Search by Artist + Release | ジャケット画像のみ取得 |
| ~USER SETTINGS | タグ出力設定 |

検索結果を確認し、対象リリースを選んでファイルとトラックの順番を照合してから保存します。初回はファイルのコピーで確認することを推奨します。

### 元版から維持したタグと設定

BPM、INITIALKEY（Camelot、Camelot 2桁、Musical、Musical short、Open Key）、GENRE/サブジャンル、COMMENT、ARTIST、TITLE、ALBUM、ALBUMARTIST、MIXARTIST、ISRC、PUBLISHER、CATALOG # / CATALOGNUMBER、UPC、DATE、YEAR、TRACK、TOTALTRACKS、カバー画像、BEATPORT_*、WWW、RELEASETIME、DISCNUMBER、DISCTOTAL、MEDIATYPE、STYLE、COMPILATION。

- Original Mix の削除、feat. の表記、VA/Various Artists/空欄設定
- House ジャンルの名称変更、カタログ番号の ALBUM 追記、レーベル名除去
- トラック番号のゼロ埋め、曲数付記、日付フォーマット
- カバー画像 1400x1400 / 元画像 / なし、追加タグの有効・無効

元の `.settings` の設定内容と13個の `.src`、4個の `.inc` のパーサーは維持しています。違いは表示名、最小バージョンの Mac 指定の削除、ローカル接続 URL だけです。Mp3tag の既存の設定値（settings.json）は変更しません。

## 4. 動作確認・管理

```bash
H="$HOME/.local/share/beatport-helper/beatport_helper.py"
python3 "$H" status
python3 "$H" test "Lane 8 Brightest Lights"
```

`status` は設定ファイル、登録ユーザー、トークンの有効状態、ローカルサービスの応答を表示します。`test` は本物の Beatport API で検索します（有効なログインが必要）。トークンの文字列は出力しません。

```bash
curl --noproxy '*' http://127.0.0.1:9787/health
systemctl --user status beatport-helper.socket
systemctl --user status beatport-helper.service
journalctl --user -u beatport-helper.service -n 50 --no-pager
```

カスタムポートの場合、curl のポートを変更します。ヘルパー CLI はインストール設定からポートを読み込むので、通常は `--port` の指定は不要です。

ソケットはログイン中に有効になりますが、Python サービスは初回の問い合わせで起動します。Mp3tag.exe が見つからず処理がない状態で約45～60秒経過すると終了します。次のアクセスで自動再起動します。`status` / `curl` もサービスを起動します。Mp3tag のプロセス検出は Wine の実装に依存します。プロセスを認識できない場合でも次の検索で再起動します。

一時停止と再開:

```bash
systemctl --user stop beatport-helper.socket beatport-helper.service
systemctl --user start beatport-helper.socket
```

再ログイン（先に Mp3tag を終了してください）:

```bash
systemctl --user stop beatport-helper.socket beatport-helper.service
python3 "$H" login
systemctl --user start beatport-helper.socket
```

認証情報を消す場合は同様に停止後 `python3 "$H" logout` を実行してください。

## 5. トラブルシューティング

| 症状 | 確認事項 |
|---|---|
| No standard Mp3tag configuration found | Mp3tag を一度起動したか確認。`--wine-prefix` または `--sources-dir` を指定 |
| Failed to connect to bus / user session unavailable | sudo や SSH からではなく、Ubuntu のデスクトップのターミナルから実行 |
| Secret Service lookup failed / timed out | `libsecret-tools` と GNOME Keyring がインストール済みか、デスクトップのキーリングが解除済みか確認。必要なら再ログイン。平文保存へのフォールバックはありません |
| Connection refused / タグソース接続エラー | `curl` と systemctl のステータスを確認。Wine のネットワーク設定・プロキシも確認し、127.0.0.1 をプロキシ対象外にする |
| Address already in use | 他のアプリがポートを使用。`bash install.sh --port 9800` で変更 |
| タグソースが見えない | Mp3tag を完全に終了し再起動。`data/sources` の場所、Mp3tag 3.26 以降であることを確認 |
| Beatport login failed (HTTP 403) | 上記「HTTP 403 が発生する場合」を参照。APIの認証・権限の問題であり、Wine のフォルダやキーリングのエラーとは異なります |
| API token expired / could not be refreshed | `login --token` で利用可能なトークンを再登録し、サービスを再起動 |
| ローカルの health は正常、Beatport の検索は失敗 | `python3 "$H" test "Lane 8 Brightest Lights"` と journalctl を確認。アカウント、API の変更、利用制限、インターネット接続の可能性 |
| CERTIFICATE_VERIFY_FAILED | `sudo apt install --reinstall ca-certificates`、システム時刻、外部ネットワークを確認。外部 HTTPS の検証を無効化しない |
| ログインし直したのに古い認証情報を使う | Mp3tag を閉じ、上記の再ログイン手順を実施してサービスを起動し直す |

### systemd が使えない場合の手動運用（上級者向け）

デスクトップの Secret Service は必要ですが、systemd が利用できない場合はヘルパーを手動で起動できます。

```bash
# ZIP を展開したフォルダ内で実行
python3 helper/beatport_helper.py login
python3 tools/build_sources.py --port 9787
python3 tools/build_bandcamp.py --port 9787
python3 tools/build_extra.py --port 9787
# SOURCES は実際の設定フォルダに変更する
SOURCES="$HOME/Apps/Mp3tag/data/sources"
mkdir -p "$SOURCES"
# 既存の同名ファイルがあれば先にバックアップする
cp -i beatport-scripts/* bandcamp-scripts/* extra-scripts/* "$SOURCES/"
python3 helper/beatport_helper.py --port 9787 serve
```

このターミナルを開いた状態で Mp3tag を使用し、終了するときは Ctrl+C で停止します。自動起動版が同じポートで動いている場合は競合します。手動運用は自動インストーラーの管理対象ではありません。

## 6. 更新・アンインストール

同じ展開先または新しい版から `bash install.sh` を実行してください。保存済みのアカウントは再利用されます。上書き前に内容が異なる同名タグソースを `~/.local/share/beatport-helper/backups/<日時>/` に保存します。

```bash
bash uninstall.sh
```

Beatport のパスワードとトークンを削除するか確認されます。対話を省略したい場合:

```bash
bash uninstall.sh --purge-credentials   # 認証情報も削除
# または
bash uninstall.sh --keep-credentials    # 認証情報を保持
```

インストールした45ファイル（Beatport 18、Bandcamp 9、SoundCloud 5、Traxsource 13）のうちハッシュが一致するもの、サービス、ヘルパーを削除します。変更したスクリプト、バックアップ、他のタグソース、Mp3tag の設定や楽曲ファイルは削除しません。バックアップは自動復元しません。必要なら内容を確認して手動で戻してください。

途中でインストールが失敗した場合は、原因を修正して再度 `bash install.sh` を実行してください。メタデータが存在しないのにユニットが残っているときは `systemctl --user stop beatport-helper.socket beatport-helper.service` を実行し、`~/.config/systemd/user/beatport-helper.{socket,service}` が本パッケージのものかを確認して、必要に応じて削除後 `systemctl --user daemon-reload` を実行してください。他のサービスは削除しないでください。

## 7. ファイルとセキュリティ

| パス | 内容 |
|---|---|
| `~/.local/share/beatport-helper/beatport_helper.py` | インストールされたヘルパー |
| `~/.local/share/beatport-helper/bandcamp_helper.py` | Bandcamp 用公開メタデータアダプター |
| `~/.local/share/beatport-helper/{soundcloud_helper,traxsource_helper,public_music}.py` | 新規2サイトの公開メタデータ処理と通信共通部 |
| `~/.config/beatport-helper/config.json` | ユーザー名・APIクライアントID等（パスワード・トークンは含まない） |
| `~/.config/beatport-helper/installation.json` | ポート、Sources の場所、インストール済みファイルのハッシュ |
| `~/.config/systemd/user/beatport-helper.socket` | ローカルのソケット |
| `~/.config/systemd/user/beatport-helper.service` | ユーザーサービス |
| `~/.local/share/beatport-helper/backups/` | 上書きされたスクリプトのバックアップ |

- 認証情報は `secret-tool` を通じて Secret Service に保存します。秘密情報は標準入力で渡し、コマンドライン引数や平文ファイルには置きません。
- ローカル HTTP は IPv4 ループバックのみです。外部 API は HTTPS の証明書を Ubuntu の CA ストアで検証します。独自証明書の信頼登録は行いません。
- Host とブラウザの Origin / Sec-Fetch-Site を検証します。ただし、同一マシン上の他のローカルプロセスに対する認証機構はありません。信頼できる単一ユーザーのデスクトップで使用してください。検索内容などがログに残るため、公開前に確認してください。認証レスポンスの生データやトークンは診断ログに出力しません。
- 元版の API v4 のログイン方式に、許可された API トークンのインポート方式を追加しています。公式の開発者向け API キーを発行するものではなく、Beatport 側の仕様変更や利用規約・アクセス制限によって動作しなくなる可能性があります。個人のタグ編集に、Beatport の規約に従って利用してください。

## 8. 開発者用

```bash
python3 -m unittest discover -s tests -v
python3 tools/build_sources.py --port 9787
python3 tools/build_bandcamp.py --port 9787
python3 tools/build_extra.py --port 9787
```

`TEST-RESULTS.txt`、`CHANGELOG.md`、元の英語 README `README.original.md` を同梱しています。

## 出典・クレジット

- crackbit: 元の Beatport Helper for Mp3tag v1.2.0（2026-12-06）。[元の公開投稿](https://community.mp3tag.de/t/ws-beatport-com-by-stevehero-release-single-track-artwork-tagging/12568/1380)
- stevehero: Beatport v6 タグソースのフィールド構成と設定の着想。元版は stevehero のコードを流用していません。
- Jordi & Claude / LNDN / Audioman2000 / Florian: 添付の SoundCloud v2.28。Jordi & Claude / Will Remainunknown: 添付の Traxsource v3.0。元ファイル・クレジットは各 `*-original/` に保持。
- The_Zhu: Windows 向け Mp3tag Proxy および関連調査。
- beets-beatport4 (Samik081): Beatport API v4 ログイン方法の資料。
- [Mp3tag タグソース開発ドキュメント](https://docs.mp3tag.de/tag-sources/development/)、[Windows 版の設定フォルダ](https://docs.mp3tag.de/getting-started/installation/)。

本移植は非公式です。Beatport・Mp3tag・元作者による保証やサポートはありません。
