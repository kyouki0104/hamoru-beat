<p align="center">
  <img src="web/assets/icon.svg" width="96" alt="Hamoru Beat ロゴ">
</p>

<h1 align="center">Hamoru Beat</h1>
<p align="center">歌い手・配信者のための AI 伴奏ワークステーション<br>by 遊星（YUSEI）</p>

<p align="center">
  <img alt="version" src="https://img.shields.io/badge/version-2.0.0-8fd3ff">
  <img alt="python" src="https://img.shields.io/badge/python-3.10--3.12-5fb4ea">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-e5a56f">
  <img alt="platform" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-6a778d">
</p>

![ホーム画面](docs/images/home.png)

**実機デモ**：曲を入れる → GPU で分離 → 再生 → メインの声をオフにしてカラオケに（Windows・RTX 2060、v1.1 の画面）

![実機デモ](docs/images/demo.gif)

## なぜ作ったのか

オーディオインターフェースを買って中国語ラップを歌うようになり、配信もするようになりました。そこで毎回困ったのが次のことです。

- インスト（伴奏）版が配布されていない曲が多い
- 曲のパートによって、ハモリが欲しいところと要らないところがある
- 原曲の声を少しだけ流して歌いたいときに、切り替えがスムーズにできない
- 配信を見ている人には、何を歌っているのか歌詞が伝わらない

既存のツールも使いましたが、ハモリだけを切り替えたり、日本語の訳詞を配信に出したりはできませんでした。**自分が毎日使う道具として、足りない部分を自分で作る**ことにしたのが Hamoru Beat です。名前は日本語の「ハモる」から付けました。

## できること（v2.0）

| | 機能 | 内容 |
|---|---|---|
| 🎚 | **ローカル音源分離** | 曲をドラッグするだけで分離。GPU / CPU を自動判定、品質は3段階。音声は外部に送信しません |
| 🎤 | **3つの分け方** | ハモリ残し ／ 完全インスト ／ **3トラック（メイン・ハモリ・伴奏）** |
| 🎛 | **ミキサー** | トラックごとの音量・オン/オフ・レベルメーター。歌いながらハモリだけ切り替え |
| 🎼 | **キー・BPM 自動解析** | 分離後の伴奏から推定するので、曲データベースに載っていない曲でも使える |
| 📝 | **歌詞の同期表示** | LRC 形式に対応。±0.5秒の補正、文字サイズ・色の変更 |
| 🌏 | **日本語訳 ／ 中文訳** | 原文と訳を並べて表示。AI 翻訳（任意の API キー）または手入力 |
| 📺 | **配信用歌詞オーバーレイ** | OBS のブラウザソースに貼るだけ。透明背景・横書き/縦書き・6スタイル・プリセット |
| 🪟 | **アプリ画面**（v1.1） | ブラウザではなく専用ウィンドウで起動。デスクトップのアイコンから開ける。2回目の分離からはモデルを使い回して速い |
| 🎨 | **テーマカラー**（v1.2） | アクセント色6種類 × ダーク／ライト。タイトルバーも画面と一体、曲のジャケットも表示 |
| 🔎 | **歌詞とジャケットの取り込み**（v1.3） | 曲名・アーティストが完全一致する時間付き歌詞（LRCLIB）とジャケットを自動で探して付ける |
| 🤖 | **AI で歌詞の時間合わせ**（v1.3） | 時間のない歌詞を貼るだけで、分離したボーカルに合わせて LRC を作る（Whisper＋stable-ts、パソコンの中で処理）。タップで直す編集も |
| 📚 | **歌単・フォルダごとの分離**（v1.3） | ライブラリを歌単で分類。フォルダをドラッグすれば中の曲をまとめて分離 |
| 🌐 | **表示言語：日本語・中文・English**（v1.4） | 設定でいつでも切り替え。曲名や歌詞はそのまま、画面の文字だけが変わる |
| ㊗ | **ふりがな**（v1.4） | 日本語の歌詞の漢字に読みを表示（fugashi＋unidic-lite、パソコンの中で処理）。「運命→さだめ」のような歌の読みは曲ごとに直せる |
| 🔊 | **高音質の再生**（v1.6） | 伴奏を鳴らす出力先（声卡の伴奏用・監聴用など）を選べる。排他モードなら Windows のミキサーを通さず、そのまま声卡へ |
| ✨ | **新しい画面**（v2.0） | 画面を全面的に作り直し。日本語・中文・English、ライト／ダーク、かんたんモード |
| 📜 | **続けて歌う**（v2.0） | 次に歌う列、A-B リピート、±半音のキー変更、速さの変更 |
| 🎙 | **録音と音の高さ**（v2.0） | 伴奏を流しながら録音し、あとからミックス。お手本の旋律と自分の声の高さを表示（採点はしません） |
| 🖥 | **トレイ・ショートカット・デスクトップ歌詞**（v2.0） | 裏で動かしたまま、キー操作で切り替え。ほかのアプリの上に歌詞を表示 |
| 📋 | **歌単づくりと共有**（v2.0） | 配信で歌える曲の一覧を作り、画像や 1 つのファイルで共有。ランダム選曲も |
| 📱 | **スマホのリモコン**（v2.0） | QR コードを読むと、同じ Wi-Fi のスマホから操作できる。はじめはオフ |
| 🧪 | **AMD の GPU**（v2.0・試し） | DirectML で分離。本物の AMD の GPU ではまだ確かめていません |
| 📦 | **かんたんインストール**（v1.5） | インストーラーを開くだけ。Python や PyTorch を自分で入れる必要はなく、GPU の有無も自動で判定。新しい版が出たら、押すだけで更新 |

<table>
  <tr>
    <td><img src="docs/images/real-player.jpg" alt="再生・ミキサー画面（実機）"></td>
    <td><img src="docs/images/real-separate.jpg" alt="ローカル分離画面（実機）"></td>
  </tr>
  <tr>
    <td align="center">再生中：キー・BPM を自動で表示し、ミキサーでメインの声をオン／オフ（実機・RTX 2060）</td>
    <td align="center">ローカル分離：5分10秒の曲を GPU で約1分で分離（実機）</td>
  </tr>
  <tr>
    <td><img src="docs/images/live.png" alt="配信用歌詞の設定画面"></td>
    <td><img src="docs/images/overlay.png" alt="OBS に重ねる歌詞オーバーレイ"></td>
  </tr>
  <tr>
    <td align="center">配信用歌詞：プレビューと OBS への接続手順</td>
    <td align="center">オーバーレイ（ネオン・カラオケ）</td>
  </tr>
</table>

<sub>画面写真の曲：「心のツバサ」作詞・作曲・編曲 t.tam（フリー音楽素材 <a href="https://opentracks.com/bgm/detail/3733">OpenTracks（旧 DOVA-SYNDROME）</a>）。画面写真は v1.2 のもの。</sub>

### Hamoru Beat ならではのポイント

- **ハモリだけを独立したトラックにできる。** カラオケ用モデルとボーカル用モデルを組み合わせ、「メイン」「ハモリ」「伴奏」の3つに分けます。サビだけハモリを入れる、といった歌い方ができます。
- **キーを曲データベースに頼らず、音から推定する。** ボーカルを除いた伴奏のクロマ特徴量を、Krumhansl–Schmuckler のキープロファイル 24 種と比較します。平行調（例：F minor と A♭ major）は同じ音階なので、ピッチ補正の用途では区別しなくても結果は変わりません。
- **配信で日本語の訳詞を出せる。** 中国語や英語の歌詞でも、日本の視聴者に意味が伝わります。

## 使い方

### かんたんインストール（v1.5〜・おすすめ）

1. [Releases](https://github.com/kyouki0104/hamoru-beat/releases/latest) から `HamoruBeat-Setup-x.y.z.exe` をダウンロードして開く
2. 「Windows によって PC が保護されました」と出たら「詳細情報」→「実行」（個人制作でコード署名をしていないため）
3. インストール先を選ぶ（管理者の権限はいりません。C ドライブ以外も選べます）
4. 最後に黒い窓で部品（NVIDIA GPU の場合 約 2〜3GB）をダウンロードします。終わるとデスクトップのアイコンから開けます

- GPU があるかは自動で調べ、GPU 版／CPU 版を選びます
- 「AI で歌詞の時間を合わせる部品」（約 1GB）はインストール時に選ぶか、あとでスタートメニューの「Hamoru Beat Tools」から入れられます
- うまくいかなかったときは、スタートメニューの「Hamoru Beat Tools」→「Hamoru Beat の修復」
- アンインストールしても、分離した曲・歌詞・設定（data フォルダ）は残ります
- 新しい版は、新しいインストーラーを同じ場所に上書きで入れれば更新できます（大きな部品はダウンロードし直しません）

以下は、ソースコードから自分で動かす（開発者向けの）手順です。

### 1. 必要なもの

- Python 3.10〜3.12
- （推奨）NVIDIA GPU。CPU だけでも動きますが、1曲に数分かかります。AMD の GPU は試しの対応です（分離の画面から部品を入れます）
- 初回だけ、分離モデルのダウンロードのためにインターネット接続

### 2. インストール（Windows の例）

```powershell
git clone https://github.com/kyouki0104/hamoru-beat.git
cd hamoru-beat
python -m venv .venv
.venv\Scripts\activate

# NVIDIA GPU を使う場合は、先に CUDA 版 PyTorch を入れる
# （正確なコマンドは https://pytorch.org の「Get Started」で自分の環境を選んで確認）
pip install torch --index-url https://download.pytorch.org/whl/cu126

pip install -r requirements.txt
```

GPU がない場合は、`requirements.txt` の `audio-separator[gpu]` を `audio-separator[cpu]` に変えてからインストールしてください。

### 2-b. AI で歌詞の時間を合わせる部品（任意・約 1GB）

`install-ai-lyrics.bat` を1回ダブルクリックすると、音声認識の部品（openai-whisper・stable-ts）と small モデルが入ります。いまの GPU 版 PyTorch はそのまま使います（入れ替えません）。入れなくても、ほかの機能はすべて使えます。

### 2-c. ふりがなの部品（約 50MB）

`requirements.txt` から入れた場合はすでに入っています。v1.3 以前から使っている場合は、`install-furigana.bat` を1回ダブルクリックしてください。

### 3. 起動

`start.bat` をダブルクリックすると、Hamoru Beat が**専用のアプリ画面**で開きます（v1.1〜）。
`make-shortcut.bat` を1回実行すると、デスクトップに「Hamoru Beat」のアイコンができます。

```powershell
pythonw app.py        # アプリ画面で起動
python run.py         # ブラウザで起動（v1.0 と同じ。start-browser.bat でも可）
```

アプリ画面は Microsoft Edge WebView2 で表示します（Windows 10 / 11 には標準で入っています）。表示できない環境では、自動でブラウザ版に切り替わります。

### 4. 配信に歌詞を映す（OBS）

1. ソースの「＋」→「ブラウザ」
2. URL に `http://127.0.0.1:17890/live` を入力し、幅 1920・高さ 1080（縦長配信は 1080×1920）
3. Hamoru Beat で曲を再生すると、歌詞が自動で切り替わります

## しくみ

```
アプリ画面（pywebview）またはブラウザ（UI・Web Audio ミキサー）
   │  REST / WebSocket
   ▼
FastAPI サーバー（hamoru/server.py）
   ├─ 分離キュー → 常駐ワーカー（audio-separator / UVR・RoFormer モデル。モデルは曲をまたいで使い回す）
   ├─ キー・BPM 解析（librosa）
   ├─ 歌詞（LRC パーサー）・訳詞キャッシュ・Claude API 翻訳（任意）
   ├─ 歌詞・ジャケット検索（LRCLIB・iTunes・Cover Art Archive。送るのは曲名・アーティスト名だけ）
   ├─ AI の時間合わせ → 別プロセス（stable-ts＋Whisper、強制アラインメント）
   └─ WebSocket 中継 ──▶ /live オーバーレイ（OBS ブラウザソース）
```

| 技術 | 選んだ理由 |
|---|---|
| FastAPI + 素の JavaScript | ビルド不要で、Python だけ入っていれば動く。配信オーバーレイも同じサーバーから配信できる |
| 分離は別プロセス | GPU メモリを確実に解放でき、CPU / GPU の切り替えも環境変数で確実に効く |
| Web Audio API | 3トラックをサンプル単位で同期再生し、トラックごとの音量を遅延なく変えられる |
| WebSocket | 再生位置を 0.12 秒ごとにオーバーレイへ送り、オーバーレイ側で補間して滑らかに表示 |

## 開発ロードマップ

| 状態 | バージョン | 機能 |
|---|---|---|
| ✅ 開発完了 | v1.0 | ローカル分離（3モード）、ミキサー、キー・BPM 解析、歌詞同期、日本語訳/中文訳、配信用歌詞オーバーレイ |
| ✅ 開発完了 | v1.1 | 独立したアプリ画面、分離の高速化（2分16秒の曲で 99秒 → 25秒） |
| ✅ 開発完了 | v1.2 | テーマカラー（6色 × ダーク／ライト）、画面と一体のタイトルバー、画面の磨き込み（ジャケット・歌詞・新しいロゴ） |
| ✅ 開発完了 | v1.3 | 歌詞とジャケットの取り込み、AI で歌詞の時間合わせ、歌単・フォルダごとの分離 |
| ✅ 開発完了 | v1.4 | 表示言語（日本語・中文・English）、ふりがな（読みを曲ごとに直せる） |
| ✅ 開発完了 | v1.5 | インストーラー（1 つの窓・GPU に合わせて部品を自動ダウンロード）、新しい版のお知らせと一括更新 |
| ✅ 開発完了 | v1.6 | 高音質の再生（WASAPI 排他）・出力先の選択 |
| ✅ 開発完了 | v2.0 | 新しい画面、次に歌う列・キー変更、トレイ・デスクトップ歌詞、録音・音の高さ、歌単の共有、スマホのリモコン |
| 📋 開発予定 | v2.x | 実機での通しテスト（OBS・マイク・スマホ・AMD）、96k / 192kHz の出力、スマホで練習 |

詳しくは [docs/ROADMAP.md](docs/ROADMAP.md) を見てください。

## 開発の記録

- [docs/DEVLOG.md](docs/DEVLOG.md)：実際に使って気づいた不満 → 分析 → 判断 → 改善 の記録
- [docs/releases/](docs/releases/)：バージョンごとのテスト結果と振り返り（KPT）

このアプリは、遊星（作者）が要件・設計の判断・テストを行い、コードの実装には AI（Claude）を活用して開発しています。何を作るか、どの方法を選ぶか、どこを直すかは、自分で使った体験をもとに決めています。

## 注意事項

- 分離した音源は、個人での練習・配信の範囲で使ってください。配布や販売はしないでください。
- 音楽配信サービスの暗号化された音源（NCM・QMC・KGM など）には対応していません。著作権の保護技術を回避する機能は今後も追加しません。
- 自動翻訳を使う場合のみ、歌詞のテキストが Anthropic の API に送信されます。音声はどこにも送信されません。

## クレジット

- [audio-separator](https://github.com/nomadkaraoke/python-audio-separator)（MIT）と [Ultimate Vocal Remover](https://github.com/Anjok07/ultimatevocalremovergui) コミュニティの分離モデル
- [librosa](https://librosa.org/)（ISC）
- [FastAPI](https://fastapi.tiangolo.com/)（MIT）
- フォント：[Zen Kaku Gothic New](https://fonts.google.com/specimen/Zen+Kaku+Gothic+New)（SIL Open Font License）

## ライセンス

[MIT License](LICENSE) © 2026 遊星（YUSEI）
