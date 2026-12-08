# Bandcamp 0.5.2 — Ubuntu / Wine 統合版

対象: Ubuntu 24.04.5 LTS / Python 3.12 / Windows Mp3tag 3.26 以降 (Wine)。
Beatport Helper 1.2.0-ubuntu.4 の一部です。Bandcamp だけのためにアカウント・パスワード・API トークン・追加の pip パッケージは不要です。Beatport の認証情報は Bandcamp に送信しません。

## 1. 既存の動作環境に追加

Mp3tag を終了し、ZIP を別のディレクトリに展開してください。

```bash
cd ~/Downloads
unzip Beatport-Helper-Ubuntu-24.04-four-sites.zip -d mp3tag-four-sites
cd mp3tag-four-sites/Beatport-Helper-Ubuntu-24.04
bash install.sh --skip-login
```

従来の登録済み Sources とポートを使います。必要なら実際の Wine prefix を指定してください。

```bash
bash install.sh --skip-login --sources-dir "$HOME/.wine64/drive_c/users/$USER/AppData/Roaming/Mp3tag/data/sources"
```

Linux と Wine のユーザー名が違う場合は `$USER` の部分を Wine のユーザー名に置き換えます。シンボリックリンクはそのまま維持します。sudo は付けないでください。既存の Beatport トークン・パスワード・設定ファイルには変更を加えません。同じポートの登録済み Beatport タグソースは上書きしません。登録済みの同一ポートの Bandcamp ソースは維持します。それ以外で既存の Bandcamp ソースが異なる内容の場合は `~/.local/share/beatport-helper/backups/` にバックアップして置き換えます。インストール後に Mp3tag を再起動してください。

## 2. Tag Sources > Bandcamp

| メニュー（ファイル名由来） | 用途 |
|---|---|
| Bandcamp Album Proxy Search | ALBUM から検索 |
| Bandcamp Artist Proxy Search | ARTIST から検索 |
| Bandcamp Artist + Album Proxy Search | ARTIST と ALBUM から検索 |
| Bandcamp Album URL | WWW BANDCAMP または WWW の URL、もしくは手入力 |
| Bandcamp Track URL | WWW TRACK の URL、もしくは手入力 |
| Bandcamp Comment URL | COMMENT URL の URL、もしくは手入力 |

添付されたオリジナルのファイル名と設定キーを維持しています（メニュー表示は Mp3tag のバージョンや言語によって異なる場合があります）。検索結果の Album / Track を選択し、取得したタグを確認してから適用してください。URL は `https://<artist>.bandcamp.com/album/<slug>` または `/track/<slug>` を使用します。独自ドメイン、非公開ページ、ダウンロード・購入用 URL は対象外です。

元の `ParserScriptAlbum.inc` のタグ抽出処理は保持しているため、公開データに存在する場合、ALBUM、TITLE、ARTIST、ALBUMARTIST、TRACK、TOTALTRACKS、YEAR、RELEASETIME、COVERURL、PUBLISHER、GENRE、KEYWORDS、COMMENT、CREDITS、WWW、WWW BANDCAMP、WWW TRACK、COMMENT URL、単曲の ISRC などが元スクリプトの仕様に従って出力されます。BPM やキーなど Bandcamp の公開メタデータにない項目は補完しません。

Settings ではアルバム/トラックの検索結果表示、カバーの最大品質、トラック番号、日付、大小文字、単曲用の独立したタグ等を調整できます。`Use Ubuntu Helper for search-result tagging` を ON にすると選択結果をローカルヘルパー経由で取得します（新規インストール既定 ON、旧設定が OFF のままの場合は手動で ON）。OFF にすると検索結果から直接 Bandcamp ページにアクセスします。3種類の URL 指定ソースは常にヘルパーを使います。ブラウザプレビューは元の Bandcamp URL を開くため、旧 `browserProxy` は削除しました。

## 3. 仕組みと制限

- 既存サービスの `http://127.0.0.1:9787/bandcamp/search?q=...` が公開検索ボックスの JSON を取得します。旧 Windows 用プロキシの 8787 番ポートは不要です。既存インストールが別ポートなら、そのポートで全ソースを生成します。
- 公開検索ボックスの候補をアルバム・トラック別に問い合わせます。検索候補数は Bandcamp 側の上限に依存し、全件検索・ページングではありません。検索結果の Date はレスポンスに日付がある場合のみ表示し、なければ空欄です。詳細ページの日付は元のパーサーで取得します。
- `GET /bandcamp/page?url=...` は公開アルバム/曲ページから JSON-LD のみを抽出し、添付のタグパーサーが読める無害な HTML に整形します。カバーは Bandcamp の CDN から直接取得します。任意サイトのプロキシ、Cookie 転送、ブラウザのなりすまし、認証・アクセス制限の回避機能はありません。
- 公開検索ボックスは正式なバージョン保証付きカタログ API ではありません。Bandcamp 側で仕様変更、HTTP 403 や 429、通信制限が発生する場合はエラーを表示します。検索候補が少ない場合は検索語を絞るか、ブラウザで正しい公開 URL を確認して URL 指定ソースを使用してください。Bandcamp の規約に従い、個人のメタデータ取得に使用してください。

## 4. 動作確認

標準ポートの場合:

```bash
curl -fsS http://127.0.0.1:9787/health
curl -sS --get --data-urlencode 'q=Radiohead' \
  http://127.0.0.1:9787/bandcamp/search | python3 -m json.tool
```

検索結果の `local_url` をコピーして、HTTP レスポンスと JSON-LD を確認できます。直接 URL を試す場合は `url` の値を実在する公開アルバム/トラック URL に置き換えてください。

```bash
curl -sS -i --get \
  --data-urlencode 'url=https://ARTIST.bandcamp.com/album/SLUG' \
  http://127.0.0.1:9787/bandcamp/page
```

`HTTP 200` と `<script type="application/ld+json">` が返ればヘルパーから公開メタデータを取得できています。Beatport の確認は従来のコマンドです。

```bash
H="$HOME/.local/share/beatport-helper/beatport_helper.py"
python3 "$H" status
python3 "$H" test "Lane 8 Brightest Lights"
```

エラー時のログ:

```bash
systemctl --user status beatport-helper.socket --no-pager
journalctl --user -u beatport-helper.service -n 80 --no-pager
```

`HTTP 403` は Bandcamp 側でアクセスが拒否されたことを意味します。Beatport の再ログインでは解消しません。`429` の場合は時間をおいて再試行してください。ログを共有するときは個人情報を確認し、認証情報は貼らないでください。

## 5. テストとクレジット

同梱テスト 81 件（旧版 58 + SoundCloud・Traxsource 23）を Debian 13 / Python 3.13.5 で検証。本版での実際の Bandcamp への疎通は検証環境の DNS が利用できず未確認です。前版 ubuntu.3 はユーザーの Mp3tag で動作確認済みです。Ubuntu 24.04.5 実機、Wine/Mp3tag のパーサー実行、実際の systemd / Keyring は今回の検証範囲外です。最初は音楽ファイルのコピーでお試しください。

- `bandcamp-original/`: 添付の Bandcamp 0.5.2（変更なし、原作者のクレジットおよび CHANGELOG 含む）
- `bandcamp-scripts/`: デフォルトポートの変換済みソース
- `tools/build_bandcamp.py`: ポート対応のソース生成
- `helper/bandcamp_helper.py`: 公開 JSON / JSON-LD クライアント
- [元の Bandcamp Tag Source](https://community.mp3tag.de/t/ws-bandcamp-search-by-url/17838)
- [Mp3tag Proxy](https://community.mp3tag.de/t/71557) — 元ソースが使用する Windows 専用ツール
- [Mp3tag のタグソース仕様](https://docs.mp3tag.de/tag-sources/development/)
- [公開検索エンドポイントの実装例](https://git.canadabot.net/canadabot/SoulSync/src/commit/94644a4046abc81e3bb6acaa2dd87dcac15e609b/core/bandcamp_client.py) — 仕様調査の参考、本ヘルパーは独立実装

本統合は非公式です。
