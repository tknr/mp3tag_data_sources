# Traxsource - Firefox 連携 (1.2.0-ubuntu.6)

Firefox ではトラック・リリースの検索ページが表示される一方、Python の直接取得は HTTP 403 になる環境向けの、利用者操作によるローカル取り込みです。アクセス制限の解除ではありません。自動アクセスが拒否される場合、オンライン自動検索は復旧しません。

サイト利用規約、購入した作品の使用条件、著作権、サイトから許可された範囲に従ってください。正常に閲覧でき、保存・個人的なタグ利用が許される公開カタログ情報だけを取り込んでください。公開ページ以外には動作しません。Cookie、認証ヘッダー、セッション、ブラウザの保存パスワードを読み取らず、アクセス制限・CAPTCHA を回避したりブラウザを自動操作したりしません。自動クローリングや一括収集も行いません。

## 1. ヘルパー更新（従来と同じ）

Mp3tag を終了してから実行します。

```bash
cd ~/Downloads
unzip Beatport-Helper-Ubuntu-24.04-traxsource-firefox.zip -d mp3tag-traxsource-firefox
cd mp3tag-traxsource-firefox/Beatport-Helper-Ubuntu-24.04
bash install.sh --skip-login
curl -fsS http://127.0.0.1:9787/health
```

`version` が `1.2.0-ubuntu.6` であることを確認します。既存の Sources、シンボリックリンク、ポート、認証情報、保存済み Traxsource メタデータは維持します。Firefox アドオンは自動インストールしません。

## 2. Firefox アドオンを一時読み込み

Firefox 127 以降を対象とする未署名の試用版です。署名サービスへの登録はしていません。通常の Firefox では一時読み込みしたアドオンは再起動すると外れます。恒久的な署名済み配布版ではありません。ブラウザの署名検証を無効にする必要はありません。

1. Firefox のアドレスバーに `about:debugging#/runtime/this-firefox` と入力。
2. 「この Firefox」→「一時的なアドオンを読み込む」を選ぶ。
3. 展開したヘルパー内の `firefox-addon/manifest.json` を指定する。別途配布される `Traxsource-Firefox-Addon.zip` を直接指定しても構いません。
4. ツールバーの拡張機能（パズルピース）から `Traxsource Import for Mp3tag (local)` を選ぶ。必要ならツールバーにピン留めする。

Ubuntu の Snap 版でもネイティブメッセージングやファイル書き込み権限は不要な設計です。ただし Snap 版 Firefox での実機試験は未実施です。localhost への通信がブラウザ側で拒否される場合は、`TRAXSOURCE-403.md` のファイル読み込み方式を使用してください。

## 3. 初回のローカル接続設定

端末で、Firefox からこの PC のヘルパーへの接続専用トークンを生成します。

```bash
T="$HOME/.local/share/beatport-helper/traxsource_helper.py"
python3 "$T" browser-token
```

表示された43文字のトークンは **Beatport API トークンではありません**。Firefox アドオンの「ローカル接続トークン」にだけ貼り付けてください。チャット、Git、メールには貼らないでください。

ポートは通常 9787 のままで構いません。カスタムポートの環境では、その番号を指定してください。最初の登録に成功すると、チェックボックスをオンにしている場合は設定が Firefox のローカルストレージに保存されます。同期や外部送信は行いません。再起動後はアドオンを再読み込みし、必要な場合はトークンを再入力します。

## 4. トラック検索の確認

1. Firefox で https://www.traxsource.com/search/tracks?term=House を開く。
2. 検索結果が表示されたことを確認し、アドオンの「表示中のページを登録」を押す。成功メッセージが出るまでポップアップを開いておく。
3. `登録成功: N件` と表示されたら、次のコマンドを実行する。

```bash
curl -sS --get --data-urlencode 'q=House' \
  http://127.0.0.1:9787/traxsource/search/tracks | python3 -m json.tool
```

`results` が返ればローカル検索の登録は成功です。URL の `term` と Mp3tag の検索語（大文字・小文字を含む）を一致させます。リリース検索は https://www.traxsource.com/search/titles?term=House を同様に登録し、以下を確認します。

```bash
curl -sS --get --data-urlencode 'q=House' \
  http://127.0.0.1:9787/traxsource/search/titles | python3 -m json.tool
```

初回の実機検証は、楽曲ファイルのコピーで行うことを推奨します。

## 5. Mp3tag でタグ取得

検索一覧だけでは BPM、KEY、詳細なタグを取得できないため、選んだ楽曲の詳細ページを Firefox で開き、もう一度「表示中のページを登録」を押してください。詳細ページは `track/<ID>/<曲名>` または `title/<ID>/<作品名>` の公開ページです。

- 検索一覧と詳細を登録した場合: Mp3tag の既存の Traxsource Search メニューで同じ検索語を入力し、登録済みの楽曲を選択します。
- 曲が決まっている場合: 詳細ページだけ登録し、Mp3tag の TRACK Direct by ID または RELEASE Direct by ID で URL 内の数字 ID を指定できます。検索一覧の登録は不要です。

新しい検索語、新しい詳細ページを使う場合は、それぞれ Firefox で開いて登録します。登録したページの情報は再利用できます。サイトがオンライン取得を許可する場合は既存の直接取得処理も利用できますが、未登録で 403 の場合は従来どおり失敗します。カバー画像の実取得は画像ホストが許可することが前提です。

## 6. エラー時

- `HTTP 403: ... not paired or token invalid`: `browser-token` の出力を確認してください。Beatport のトークンとは別です。
- `ページ構造が変わっています`、`expected track ID/title not found`: 検索結果や詳細の読み込みが完了してから再登録してください。実際のサイト HTML に対する解析は未検証であり、サイト構造によっては修正が必要です。
- `NetworkError` / 接続失敗: `curl -fsS http://127.0.0.1:9787/health` でサービスを確認します。拡張機能のローカル接続権限を許可しているか、ポートが一致するかも確認します。
- 失敗時のログ（トークンやブラウザ HTML は記録しません）:

```bash
journalctl --user -u beatport-helper.service -n 80 --no-pager
```

## 7. 保存内容・無効化

アドオンは利用者の操作で現在表示しているページの最上位 DOM のうち、対象の検索行・作品ヘッダー・楽曲詳細表・関連する公開リンク等のみを抽出します。フォーム、スクリプト、認証情報や追跡クエリを含む URL は送信しません。取得したデータは HTTP の loopback (127.0.0.1) のみに送信し、ローカル接続トークンで認証します。サービスは正規化されたメタデータのみを前版と同じキャッシュに保存します。生 HTML は永続保存しません。権限は `activeTab`, `scripting`, `storage` と `http://127.0.0.1/*` のみです。

トークンを更新・無効化するには:

```bash
python3 "$T" browser-token --rotate
python3 "$T" browser-revoke
```

前者は既存の接続トークンを無効化して新しい値を表示、後者は接続トークンを削除します。アドオンの「接続設定を消去」で Firefox 側の値も削除できます。ヘルパーのアンインストールでもサーバー側のトークンは削除されます。アドオン本体は Firefox で削除してください。個別のキャッシュの削除は従来の `remove-import` コマンドを利用します。

## 8. 検証範囲

- Debian 13 / Python 3.13.5: 自動テスト103件（既存93件、新規10件）成功。ローカル POST、トークン検証、403 から登録への切り替え、4種のページ取得を模擬 HTML で確認。
- Chromium 144 の合成 DOM（テスト用 URL を注入、外部通信なし）: 正常5ケース、拒否3ケースに成功。
- Python 3.12 構文互換、JavaScript 構文、Bash 構文チェック成功。
- Firefox 本体でのアドオン実行、実際の Traxsource の DOM、Ubuntu 24.04.5、Snap、Wine/Mp3tag GUI での実機確認は未実施。オンライン403は解消していません。

参考: Mozilla Extension Workshop の一時インストール手順 https://extensionworkshop.com/documentation/develop/temporary-installation-in-firefox/ 、MDN activeTab / scripting / host_permissions の仕様。Traxsource 利用規約 https://www.traxsource.com/terms-of-service 。
