# CLAUDE.md — Hamoru Beat の開発メモ（Claude Code 用）

この会話の続きを Claude Code で進めるための引き継ぎです。最初にこれと `docs/DEVLOG.md`（最新の数件）と `docs/ROADMAP.md` を読んでください。

## 作者とのやり取り
- 作者：遊星（kk / GitHub: kyouki0104）。**作者が中国語で書いたら、必ず中国語で返す（英語にしない）**。
- アプリの画面の文字・README・DEVLOG・リリースノートは**日本語**（画面は i18n で中文・English にも切り替わる）。
- 作者が自分の PC でやる手順（git・テスト・インストール）は**1 つずつ順番に**渡す。git / cmd のコマンドは 1 行ずつコードブロックに。作者が「全部まとめて」と言ったときだけまとめて出す。
- 作者は git status などのスクリーンショットを送ってから次に進むことが多い。
- 変更したら**必ず `docs/DEVLOG.md` に 1 件追記**（要約だけ。会話の生ログ・秘密の値は書かない）。

## 守ること（変えない方針）
- 開発は `dev` ブランチ。`main` はリリースのときだけ `dev` をマージ。
- 歌詞・ジャケットは公開されている正規の手段だけ：LRCLIB、Apple の iTunes Search API（ジャケットの近くに「Apple Music で見る」リンク・18 回/分まで）、MusicBrainz / Cover Art Archive。
- **網易雲・QQ 音楽などの非公式 API は使わない。音楽サービスへのログインを求めない。NCM / QMC / KGM などの暗号化の解除は実装しない**（規約・著作権・技術的保護手段の回避にあたるため。作品集として公開しているので特に避ける）。
- 他のアプリ（电音助手など）のコードを逆コンパイル・抽出しない。見てよいのは画面の見た目だけ。
- 著作権のある歌詞をこちらで取ってきたり貼ったりしない（作者やユーザーが自分で貼る）。README や GitHub に歌詞・ジャケットを載せない。
- API キーは `data/settings.json`（git に入らない）だけに保存。
- パスワード・2 段階認証の回復コードは扱わない（作者が自分で入力する）。

## 動かし方
- 開発版の場所：`F:\Hamoru-Beat-v1.0.0\Hamoru`（`.venv` あり、Python 3.11、PyTorch 2.14.1+cu126、RTX 2060）。
- 起動：`start.bat`（アプリの窓）／`start-browser.bat`（ブラウザ）。デスクトップのショートカットは「Hamoru Beat Dev」。
- Python 側を変えたら、アプリを完全に閉じて `start.bat` で開き直す（JS/CSS は no-cache なので再読み込みで反映）。
- テスト：`.venv\Scripts\python -m pytest -q`（v1.6 作業中で 65 件。`tests/conftest.py` が一時フォルダを使うので本物の data は汚れない）。
- インストーラー版（テスト用）：`F:\Hamoru Beat`。開発版と同時には開けない（同じポート 17890）。

## しくみ（主なファイル）
- `app.py`：pywebview（WinForms + WebView2）の枠なしの窓。サーバーは 127.0.0.1:17890。部品が足りないときはメッセージボックス。
- `hamoru/server.py`：FastAPI。`hamoru/config.py`（設定・`INSTALLED` 判定）、`library.py`、`separation.py`（audio-separator を常駐の子プロセスで）、`analysis.py`（キー・BPM）。
- 歌詞：`match.py`（LRCLIB・iTunes・CAA の検索と「曲名とアーティストが完全一致」の判定）、`autofill.py`、`align.py` / `align_worker.py`（stable-ts + whisper small で時間合わせ、`_torchaudio_shim.py`）、`setup_ai.py`。
- 再生（v1.6・DEVLOG #80）：`player.py`（sounddevice で WASAPI へ直接出す・共有／排他・出力先は設定の audio）。画面の `NativeEngine` が `/api/player` を呼ぶ。sounddevice がなければ app.js の Web Audio の `Engine` で再生。
- `importer.py`：分離済みの伴奏・声・LRC・ジャケットの取り込み（画面は `#/import`・DEVLOG #91）。分離の一時停止・取り消し・起動時の片づけは `separation.py`（#90）。
- `nowplaying.py`：Windows の「再生中」の表示に曲名・位置を知らせる（pythonnet・DEVLOG #86）。
- `furigana.py`（fugashi + unidic-lite）、`playlists.py`、`translate.py`、`updater.py`（新しい版のお知らせと一括更新）、`_nowindow.py`（cmd の窓を出さない）。
- 画面：`web/index.html`、`web/assets/app.js`・`app.css`。表示言語は `web/assets/i18n.js` + `i18n-dict.js`（**日本語の文がそのままキー**。新しい文を足したら中文・English も対応表に足す。テストが 3 言語そろっているか確かめる）。
- インストーラー：`installer/hamoru.iss`（Inno Setup・**UTF-8 BOM 1 つ**。1 つの窓を [Code] で自分で描いている）、`hamoru/bootstrap.py`（部品のダウンロード）、`hamoru/setup_ui.py` + `web/setup.html`（部品の準備画面）。安装包は `.github/workflows/installer.yml`（dev に push で試作、`v*` タグで Release に添付）。

## リリースの流れ
1. `hamoru/__init__.py` の版・`tests/test_api.py` の版・ROADMAP・README・アプリ内のロードマップ（app.js の配列）・`docs/releases/vX.Y.Z.md` をそろえる。
2. dev で commit → push → main にマージ → push → `git tag vX.Y.Z` → `git push origin vX.Y.Z`。
3. GitHub Actions が安装包を作って Release に付け、**題名と本文も自動で入れる**（v1.6.1 から・DEVLOG #83）。本文は `docs/releases/vX.Y.Z.md` の中身、題名はその中の `- **題名**：vX.Y.Z — …` の行。この行がないとテスト（test_release.py）が落ちる。

## いまの状態（2026-12-15）
- **v1.6.0 リリース済み**（2026-12-16・高音質の再生・出力先の選択。DEVLOG #80・#82）。
- 実機で未確認：アプリ内の「今すぐ更新」（次の版を出したときに確かめる）、v1.4 の表示言語の切り替え・読みを直す・分離中に cmd の窓が出ないか、「封面：」の行がスタッフの行として先頭に残るか、曲に埋め込まれたジャケットの取り込み。
- **次は v1.7「音程ガイド・採点／録音」**。そのあと v1.8（区間ごとのハモリ切り替え・字幕スタイル・背景画像）、v1.9（スマホをリモコンに）、v1.x の最後に OBS での通しテスト。v2.x：高音質出力・ショートカット・スマホで練習。電音（ピッチ補正）は別のアプリ。
- 使っていない古いファイル：`installer/wizard-large*.bmp`、`installer/wizard-images.html`（#77 で 1 つの窓にしたため。消してよい。消すならテストの参照も確認）。
