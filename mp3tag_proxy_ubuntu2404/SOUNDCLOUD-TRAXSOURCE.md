# SoundCloud / Traxsource — Ubuntu・Wine 統合版

対象: Ubuntu 24.04.5 LTS、Python 3.12、Windows Mp3tag 3.33 以降（Wine）。
Beatport Helper `1.2.0-ubuntu.6` の一部。SoundCloud と Traxsource の公開ページからタグ情報のみを取得するため、これらのサイトのアカウント・トークンや追加 pip パッケージは不要です。サイト側がアクセスを許可することが前提です。

## 更新

Mp3tag を終了し、ZIP を以前の展開先とは別の場所に展開します。

```bash
cd ~/Downloads
unzip Beatport-Helper-Ubuntu-24.04-traxsource-firefox.zip -d mp3tag-traxsource-firefox
cd mp3tag-traxsource-firefox/Beatport-Helper-Ubuntu-24.04
bash install.sh --skip-login
```

前版の `installation.json` からポートと Sources フォルダを引き継ぎます。登録済みのフォルダを明示することもできます。

```bash
bash install.sh --skip-login \
  --sources-dir "$HOME/.wine64/drive_c/users/$USER/AppData/Roaming/Mp3tag/data/sources"
```

Wine のユーザー名が Linux と異なる場合は `$USER` を置換してください。リンク先の実パスを直接指定せず、従来の `data/sources` を指定できます。保存済み Beatport トークン・設定には変更を加えません。既存の同名ソースはバックアップ対象ですが、登録済み同一ポートのソースは維持します。Mp3tag を再起動してメニューを更新してください。

## SoundCloud WS V2.28

Tag Sources → SoundCloud WS V2.28 の下に次の項目が表示されます（アンパサンドによるショートカットや表記はバージョン・言語によって異なる場合があります）。

| メニュー | 用途 |
|---|---|
| SoundCloud WS V2 | Artist / Title の検索欄を使って検索 |
| SoundCloud Direct by URL | 公開トラック URL を入力（WWW タグで初期表示） |

例: `https://soundcloud.com/artist-slug/track-slug` （実際の公開 URL に置き換えてください）。プロフィール、セット、短縮共有 URL、非公開トラックには対応していません。検索結果は公開HTMLの掲載候補に限られます。見つからない場合はブラウザで公開トラックのURLを確認して直接取得してください。

元 `.inc` の実装に合わせ、TITLE、ARTIST（投稿者）、MIXARTIST（投稿者）、GENRE、TAGS、PUBLISHER、COPYRIGHT、WWW、WWWARTIST、WWWPAYMENT、COMMENT（説明）、SUBTITLE、ORIGARTIST、YEAR、RELEASETIME、COVERURL を出力します。元 README に記載されている ALBUMARTIST と UNSYNCEDLYRICS は添付 `.inc` では出力されていないため、今回も追加していません。存在しない情報は補完しません。設定のキーと既定値は添付ファイルと同じです（YEAR の実際の既定値は YYYY）。GENRE はサイトのジャンル、最初のタグ、全タグ、出力なしから選べます。アートワークが無い場合は投稿者のアバターを使用します。

## Traxsource by Jordi & Claude v3.0

Tag Sources → Traxsource by Jordi & Claude。

| メニュー | 用途 |
|---|---|
| TRACK Search by Artist | アーティスト名 |
| TRACK Search by Title | 曲名 |
| TRACK Search by Artist + Title | アーティスト名＋曲名 |
| TRACK Direct by ID | TRAXSOURCE_TRACKID または手入力 |
| RELEASE Search by Artist | アーティスト名 |
| RELEASE Search by Album | アルバム名 |
| RELEASE Search by Artist + Release | アーティスト名＋アルバム名 |
| RELEASE Direct by ID | TRAXSOURCE_TITLEID または手入力 |

トラック取得では TITLE（ミックス名付き）、ARTIST、ALBUMARTIST、MIXARTIST、ALBUM、PUBLISHER、GENRE、BPM、INITIALKEY、LENGTH、YEAR、COVERURL、WWW、COMMENT、TRAXSOURCE_TRACKID、TRAXSOURCE_TITLEID を取得します。RELEASETIME は元設定どおり既定 OFF、ON にすると ISO 8601 形式で出力します。INITIALKEY は Traxsource 表記（F#maj など）のままです。リリース取得は添付版と同様にリリースヘッダ情報（ALBUM、ALBUMARTIST、PUBLISHER、CATALOG #、YEAR、COVERURL、WWW、TRAXSOURCE_TITLEID 等）が対象であり、リリース全曲のトラック別タグ付けは行いません。

旧スクリプトが依存していた HTML コメントと固定属性順の代わりに HTML 要素を解析します。タイトル内アイコン、改行なしHTML、先行予約日付も模擬HTMLで検証しました。存在しない/取得できないタグは空欄扱いで出力しません。検索結果は最大99件・1ページ分です。

## 動作確認

標準ポート 9787 の場合。カスタムポートの場合は置き換えます。

```bash
curl -fsS http://127.0.0.1:9787/health

curl -sS --get --data-urlencode 'q=Lane 8' \
  http://127.0.0.1:9787/soundcloud/search | python3 -m json.tool

curl -sS --get --data-urlencode 'q=House' \
  http://127.0.0.1:9787/traxsource/search/tracks | python3 -m json.tool

curl -sS --get --data-urlencode 'q=House' \
  http://127.0.0.1:9787/traxsource/search/titles | python3 -m json.tool
```

検索結果の `local_url` を curl で取得すると選択した候補の詳細 JSON が確認できます。ID指定は `GET /traxsource/track/<数字ID>` または `/traxsource/title/<数字ID>`。SoundCloud は `GET /soundcloud/page?url=<URLエンコードした公開トラックURL>`。

```bash
# 検索・詳細が失敗する場合
systemctl --user status beatport-helper.socket --no-pager
journalctl --user -u beatport-helper.service -n 80 --no-pager
```

- `HTTP 403` / `access challenge` : 上流サイトがアクセスを拒否しています。Beatport の再ログインでは解決しません。ブラウザで正常にアクセスできるかを確認してください。ヘルパーは保護機構を回避しません。
- `HTTP 429` : 頻度制限。時間をおいて再試行してください。
- `no public track results` : SoundCloud の公開HTMLに候補なし。URL指定で試してください。
- `expected track ID/title not found` : Traxsource のレイアウト変更、対象ページの不在など。誤ったページからタグを作成せずエラーにします。
- DNS / TLS エラー: ネットワークや時刻、CA証明書を確認してください。TLS検証は無効にしないでください。

## Traxsource 403 の場合

新版では、Firefox で正常表示された公開ページの許可された情報を、利用者がボタンを押すことで登録できます。操作方法は **[TRAXSOURCE-FIREFOX.md](TRAXSOURCE-FIREFOX.md)** を参照してください。従来の保存済み HTML 読み込みは **[TRAXSOURCE-403.md](TRAXSOURCE-403.md)**。いずれも自動アクセスの403を解除する機能ではありません。

## 仕組み・検証・出典

従来の Python / systemd ユーザーサービスに `soundcloud_helper.py`、`traxsource_helper.py`、`public_music.py` を追加。外部へは公開HTTPSページのみアクセスし、ローカルへは正規化JSONだけ返します。許可されたサイト・パス以外へリダイレクトしません。Beatportの認証情報は共有しません。短時間キャッシュとサイトごとの間隔制御を行います。公開ページ仕様やサービスの利用規約に依存します。公式 API を発行するものではなく、認証やアクセス制限の回避機能はありません。

Debian 13 / Python 3.13 にてオフライン103件（前版93件、新規10件）成功。Chromium の模擬 DOM 8ケース成功。Firefox のアドオン実行は未検証。Python 3.12構文互換も確認。検証環境は DNS が利用できず、実サイト接続・Wine版 Mp3tag の実際のパーサー動作・Ubuntu 実機は未検証です。最初は音楽ファイルのコピーで試してください。

- 添付 `SoundCloud_WS_V2.28_by_Jordi_and_Claude.zip` / `Traxsource_by_Jordi_and_Claude_v3.0.zip` の元ファイルは各 `*-original/` に収録。クレジットは元 README を参照。
- Jordi & Claude: https://community.mp3tag.de/t/ws-beatport-traxsource-soundcloud-updated-fixed-scripts-2026-by-jordi-claude/71123
- TraxsourceのHTML変更報告: https://community.mp3tag.de/t/mp3tag-proxy-beatport-traxsource-qobuz-w-o-403-bandcamp-search-back-and-maybe-more/71557
- Mp3tag開発ドキュメント: https://docs.mp3tag.de/tag-sources/development/
