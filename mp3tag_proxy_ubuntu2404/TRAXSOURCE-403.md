# Traxsource の HTTP 403 対応（従来の HTML ファイル取り込み）

1.2.0-ubuntu.6 では Firefox で開いたページをボタン操作で登録する方法も選べます。[TRAXSOURCE-FIREFOX.md](TRAXSOURCE-FIREFOX.md) を参照してください。

## 原因と制約

`/traxsource/search/tracks` と `/traxsource/search/titles` はローカルサービスに届いています。
元の v3.0 の検索先である `https://www.traxsource.com/search/tracks?term=...` / `search/titles?term=...` が HTTP 403 を返す場合、Python の HTML 解析処理には到達していません。
403 だけでは、Bot 対策、接続元や頻度の制限、他のサーバー設定のどれかまでは断定できません。公式公開資料で確認できた API はレーベル向けの売上・統計用 Reporting API であり、一般利用者向けの楽曲検索 API は確認できませんでした。
本版は HTTP 403 を解除するものではありません。アクセス制限を回避する処理、ブラウザの偽装、Cookie や認証情報の転用、CAPTCHA の自動処理は行いません。

## 更新

Mp3tag を閉じ、ZIP を新しいディレクトリに展開して `bash install.sh --skip-login` を実行します。
旧版のポートと Sources フォルダを引き継ぎます。同じポートで登録済みのタグソース、Beatport の認証情報は保持します。追加の apt / pip パッケージは不要です。

```bash
curl -fsS http://127.0.0.1:9787/health
```

`version` が `1.2.0-ubuntu.6` であることを確認します。

## ブラウザとローカルの切り分け

ブラウザで以下を通常どおり開きます。

- https://www.traxsource.com/search/tracks?term=House
- https://www.traxsource.com/search/titles?term=House

ブラウザでも拒否される場合、Traxsource のサポートへお問い合わせください。ヘルパーでは解除できません。
ブラウザでは閲覧でき、利用規約・権利上保存と個人的なタグ利用が許されている場合に限り、次のオフライン読み込みが可能です。

## 検索結果を読み込む

1. Firefox 等で検索結果が表示されてから、Ctrl+S で保存します。ファイルの種類は「Web ページ、HTML のみ」を選び、例えば `~/Downloads/trax-tracks.html` に保存します。検索フォームの実際の URL と検索語を確認してください。別の検索結果やアクセス拒否ページは使用しません。
2. 端末で実行します（パスは保存先に置き換えます）。

```bash
T="$HOME/.local/share/beatport-helper/traxsource_helper.py"
python3 "$T" import-html \
  'https://www.traxsource.com/search/tracks?term=House' \
  "$HOME/Downloads/trax-tracks.html"

curl -sS --get --data-urlencode 'q=House' \
  http://127.0.0.1:9787/traxsource/search/tracks | python3 -m json.tool
```

`Imported ... search results` と表示されると、同じ検索語の結果をローカルから読み込めます。Mp3tag の TRACK Search で `House` を入力して確認してください。リリースは `/search/titles?term=House` をブラウザで開き、別の HTML ファイルとして同様に登録します。検索語・種類ごとに登録が必要です。検索語は大文字・小文字も含めて一致させます（空白の連続は正規化されます）。

## 選択したトラック・リリースの詳細も読み込む

検索一覧だけでは BPM、キー、ラベル、カバーなどすべての詳細を取得できないため、詳細ページも別途必要です。詳細のオンライン取得が許可されていれば自動取得されますが、403 の場合は詳細ページをブラウザで正常に開き、HTML のみ保存してください。

以下は架空 ID の例です。実際の URL は検索結果の `url` またはブラウザのアドレスバーに表示されるものを使用してください。URL は数字 ID のみでも末尾のスラッグ付きでも利用できます。

```bash
python3 "$T" import-html \
  'https://www.traxsource.com/track/123/example' \
  "$HOME/Downloads/trax-track.html"

curl -sS http://127.0.0.1:9787/traxsource/track/123 | python3 -m json.tool
```

リリース詳細は `https://www.traxsource.com/title/<数字ID>/<slug>` を登録します。
詳細を登録した後、Mp3tag で検索結果を選択するか、対象ファイルの TRAXSOURCE_TRACKID / TRAXSOURCE_TITLEID を使用した Direct by ID を実行します。元のタグ出力設定に従います。カバー画像 URL は取得可能な場合のみ登録され、画像自体の取得は別途サイトが許可することが前提です。

## 保存・削除とエラー

- 読み込みは完全にオフラインで実施され、HTML・Cookie・ブラウザのプロファイル・Beatport の認証情報はサービスへ送信されません。
- 解析済みのメタデータ JSON のみ `~/.cache/beatport-helper/traxsource-imports/` に保存します。ディレクトリは 0700、ファイルは 0600。保存済みの HTML 原本は利用者が管理し、不要なら削除してください。公開ページ以外、アカウントや決済情報を含むページは読み込ませないでください。
- 登録済みデータは同じ URL / 検索語に対してオンライン取得より優先され、期限なしで利用できます。再登録で更新し、次のコマンドで削除できます。

```bash
python3 "$T" remove-import 'https://www.traxsource.com/search/tracks?term=House'
```

- `no matching public results or page layout changed` / `expected track ID/title not found` は、保存した HTML に必要な要素がない、ページ構造の変更、または URL とファイルの不一致を示します。アクセス拒否ページや空の結果を無理にタグへ書き込むことはありません。検索結果に関しては、指定した URL と保存したファイルの組み合わせが正しいことを利用者が確認してください。
- オンラインの 401/403 は60秒、429 は300秒、同じ種類の取得を一時停止します（ヘルパープロセス内）。JSON の `browser_url` と `retry_after_seconds` で案内します。登録済みデータはその間も利用できます。
- systemd や Mp3tag の再起動は、個別ページ登録後には不要です。
- アンインストール時もローカル読み込みデータは保持されます。不要なデータは `remove-import` で消すか、内容を確認してから上記キャッシュディレクトリを削除してください。

## 検証と資料

Debian 13 / Python 3.13 の模擬 HTML と HTTP レスポンスで確認。実際の Traxsource HTML、Ubuntu 24.04.5 実機、Wine の Mp3tag での今回のオフライン経路は未検証です。以前の ubuntu.4 では SoundCloud が実機で動作したとの報告を受けています。

- 元の検索先: 添付 Traxsource by Jordi & Claude v3.0 の TRACK/RELEASE Search.inc
- 403 に関する報告: https://community.mp3tag.de/t/mp3tag-proxy-beatport-traxsource-qobuz-w-o-403-bandcamp-search-back-and-maybe-more/71557
- Traxsource Reporting API: https://traxsourcelabels.zendesk.com/hc/en-us/articles/4403014787099-Implementation-of-Traxsource-API
- 利用規約: https://www.traxsource.com/terms-of-service
- サポート: https://traxsource.zendesk.com/hc/en-us/articles/115002379146-Customer-Support
