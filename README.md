# AI Coach — Slay the Spire 2 の対人コーチングMOD

[English](#english) · [中文](#中文)

自分でプレイしながら、AIの意見を画面で見られるMODです。AIは強化学習で学習したEMAモデル(最終版の36層、約1.27億パラメーター)で、6キャラクターすべて、A10とDreadで学習しています。**MODは見せるだけで、クリックも自動プレイもしません。**

- 選択のたびに、AIが選ぶ手と確率をパネルに出し、上位3手をカードやボタンの上にも表示します。
- 勝率、戦闘後のHP、残り階数の予測を出します。
- あなたの手をAIの手と比べ、一致率を数えます。ランが終わると、差が大きかった5つの選択を並べます。
- 対象は戦闘、マップ、報酬、カード選択、イベント、ショップ、休憩、宝箱です。マルチプレイには対応していません。
- ゲームと同じ17言語で表示できます。

このMODは最小限の機能しかありません。自分の使い方に合わせて、自由に改造することをおすすめします。改造したMODの配布も歓迎です。

AIモデル（更新番号 `80312`）をFigshareで公開しています。DOI [10.6084/m9.figshare.35510521.v1](https://doi.org/10.6084/m9.figshare.35510521.v1)

## AIの強さ

AIが自分でプレイしたときの勝率です。各マス1,024戦、合わせて12,288戦で、かっこ内は95%信頼区間です。

| キャラクター | A10 | Dread |
|---|---|---|
| Ironclad | 93.1% (91.3–94.5) | 49.2% (46.2–52.3) |
| Silent | 93.7% (92.0–95.0) | 42.5% (39.5–45.5) |
| Defect | 94.6% (93.1–95.9) | 55.0% (51.9–58.0) |
| Regent | 94.9% (93.4–96.1) | 49.8% (46.7–52.9) |
| Necrobinder | 91.1% (89.2–92.7) | 43.4% (40.4–46.4) |
| Fool | 81.4% (78.9–83.7) | 25.5% (22.9–28.2) |
| **6キャラ平均** | **91.5%** (5,620勝 / 6,144戦) | **44.2%** (2,717勝 / 6,144戦) |

## 使い方

Codex などのAIエージェントに「https://github.com/jkomiyama/sts2_coaching をMODとしてインストールする方法。MODを導入する前に、セーブデータのバックアップを取っておいて。」などと聞くのがおすすめです。手順を案内し、そのまま実行もしてくれます。

### かんたん導入(おすすめ)

#### Windows

必要なもの: Windows、ゲーム本体 v0.115.0、インターネット接続、空き容量 約5GB。.NET SDK や Python は要りません。NVIDIAのGPUがあれば使い、なければCPUで動きます。

1. [Releases](https://github.com/jkomiyama/sts2_coaching/releases) から `Sts2Coach-…zip` をダウンロードし、好きな場所に展開します。
2. ゲームを閉じて、展開したフォルダーの `install.bat` をダブルクリックします。AIの実行環境(PyTorch)とモデル(約1GB)を自動でダウンロードし、MODをゲームに入れます。初回は数分〜十数分かかります。
3. 普通にゲームを起動します。MODを読み込むか聞かれたら許可してください。

初回にWindowsのファイアウォールが「Python の一部の機能をブロックしました」と聞いてきたら、ブロックしたままでかまいません。AIとの通信はこのPCの中だけ(127.0.0.1)で、外からの接続は要りません。

展開したフォルダーはAIが使うので、消したり動かしたりしないでください(動かしたら `install.bat` をもう一度実行します)。外すときは `uninstall.bat` です。

#### Mac

必要なもの: Apple シリコン(M1以降)のMac、Steam版のゲーム本体 v0.115.0、インターネット接続、空き容量 約3GB。.NET SDK や Python は要りません。AIはCPUで動きます。

1. [Releases](https://github.com/jkomiyama/sts2_coaching/releases) から `Sts2Coach-…-macos-arm64.zip` をダウンロードして展開します。
2. ゲームを閉じて「ターミナル」を開き、`bash ` と入力してから(最後に空白)、展開したフォルダーの `install.sh` をウインドウにドラッグして Return を押します。`--language jpn` と、ゲームが見つからないときの `--game "ゲームのフォルダー"` を付けられます。
3. 普通にゲームを起動します。MODを読み込むか聞かれたら許可してください。

書き込む場所は、ゲームの `SlayTheSpire2.app/Contents/MacOS/mods/Sts2Coach` と `~/Library/Application Support/Sts2Coach` だけです。AIは後者にコピーされるので、展開したフォルダーは動かしてもかまいません。外すときは `bash uninstall.sh` です(設定と記録も消すなら `--purge`)。

アプリの中にファイルを置くので、`codesign --verify` はゲームの署名を不正と報告します(ゲームは起動し、外せば元に戻ります)。ゲームの更新や修復のあとにMODが消えていたら、`install.sh` をもう一度実行してください。

### 開発者向け(ソースから)

#### Windows

必要なもの: 上に加えて .NET 9 SDK、Python 3.12(または [uv](https://docs.astral.sh/uv/))。PowerShellで、このフォルダーから順に実行します。

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1                                    # Python環境(約4GB)。GPUなしは -Cpu
powershell -ExecutionPolicy Bypass -File scripts\fetch_model.ps1                              # モデル(約1GB)をダウンロード
powershell -ExecutionPolicy Bypass -File scripts\build.ps1                                    # MODのビルド
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Language jpn                    # ゲームの mods\Sts2Coach へ導入
```

あとは普通にゲームを起動します。AIはゲームと一緒に起動し、一緒に終了します。このフォルダーはMODが使うので、動かしたら `install.ps1` をもう一度実行してください。外すときは `install.ps1 -Uninstall` です。

#### Mac

必要なもの: 上の「Mac」に加えて .NET 9 SDK。このフォルダーから順に実行します。

```bash
bash scripts/macos/build.sh                # MODのビルド
bash install.sh --language jpn             # Python環境、モデル(約1GB)、ゲームへの導入
```

#### キー(Windows・Mac共通)

| キー | 動作 |
|---|---|
| F6 | カードやボタンの上の表示を切り替える |
| F7 | 「先に考える」モード。自分で指すまで助言を隠す |
| F9 | 隠した助言を今だけ見る |
| F8 | パネルを隠す・戻す |

Macでは、キーボードの設定によっては `fn` と一緒に押します。

パネルはドラッグで動かせます。言語は右上のメニューで変わります。`Auto` はゲームの言語に合わせます。カードや敵の名前は、いつもゲームの言語で出ます。

### モデルの更新

**Windows:** `update_model.bat`(ソースからなら `scripts\fetch_model.ps1`)を実行すると、公開しているモデルが新しくなっていれば取り直します。ゲームは開いたままでよく、次の起動から新しいモデルを使います。ダウンロード先は GitHub 上の `model_source.json` で管理しているので、リンクが変わっても配布し直す必要はありません。新しいモデルが今のコードで読めない(ネットワークの作りが変わった)ときは今のモデルを残し、新しいリリースのダウンロードを案内します。`-ModelUrl` と `-InfoUrl` で別のリンクも指定できます。学習サーバーから直接取るときは `-Server root@<アドレス> -Port <ポート> -Folder <チェックポイントのフォルダー>` を付けます(次からは引数なしで同じサーバーから取ります)。サイズと読み込みを確かめてから置き換えるので、壊れたファイルや読めないモデルのときは、今のモデルが残ります。

**Mac:** `bash update.sh` を実行します。公開リンクからの取得と、置き換える前の確認はWindowsと同じです。

### リリースとモデル更新(配布する人向け)

- **Windows:** `scripts\make_release.ps1` で `dist\release\Sts2Coach-<MODの版>-game<ゲームの版>.zip` ができます。**Mac:** `bash scripts/macos/make_release.sh` で、同じ場所に `Sts2Coach-<MODの版>-game<ゲームの版>-macos-arm64.zip` ができます。これを GitHub Releases に載せます。DLLはゲームの版に合わせてビルドされるので、ゲームが更新されたら作り直して新しいリリースを出します。
- モデルだけを新しくするときは、Dropbox の同じファイル(`coach-latest-ema.pt` と `.json`)を上書きします。共有リンクはそのままなので、利用者は `update_model.bat`(Macは `update.sh`)で受け取れます。リンクが変わったら `model_source.json` を書き換えてプッシュします。
- ネットワークの作りが変わったモデルは、`server` のコードを合わせたうえで新しいリリースとして出します。

### 設定と記録

**Windows:** `%LOCALAPPDATA%\Sts2Coach`、**Mac:** `~/Library/Application Support/Sts2Coach` にあります。

- `Sts2Coach.config.json`: 言語、キー、表示する手の数、パネルの大きさ(`hud_scale`)、`device`(`auto`、`cuda:0`、`cpu` など)
- `decisions-日付.jsonl`: すべての選択と、あなたの手、AIの上位5手
- `coach.log`、`server.log`: 動かないときに見るログ

## 助言の読み方

- 確率は「AIがその手を選ぶ割合」で、「その手の勝率」ではありません。
- AIは先読み(探索)をしません。今の盤面をネットワークに1回通して手を選ぶだけなので、応答は速い一方、長い手順を正確に読み切る場面は苦手です。
- 同じカードが何枚かあるときは1行にまとめ、確率を足しています(`×3`)。
- 学習で選べなかった手(枠が空いているのにポーションを捨てる、など)には順位を付けません。
- 対応するのは v0.115.0 です。ゲームが更新されて語彙が変わると、助言は当てになりません。

## 仕組み

ゲーム内のC#が盤面と選択肢を読み、学習時と同じ形式のフレームにして、同じPCのPythonへ送ります(127.0.0.1のみ)。Pythonがモデルで推論し、手ごとの確率を返します。

| 場所 | 内容 |
|---|---|
| `mod/src` | MOD本体。パネル、言語、サーバーの起動、手の比較 |
| `mod/SpireAdvisor`、`mod/HostSrc`、`mod/Shim` | 盤面の読み取りとフレーム作成([spire-advisor](third_party_licenses/spire-advisor.LICENSE)、MIT) |
| `mod/lang` | 17言語の文 |
| `server` | 推論サーバー。`server/spire` は [SpireNet](third_party_licenses/spirenet.LICENSE)(MIT) |
| `tests` | 下のテスト |

### テスト

**Windows:**

```powershell
.venv\Scripts\python tests\server_check.py                                # サーバーだけ
scripts\build.ps1 -Test; .venv\Scripts\python tests\play_in_game.py C:\sts2-test   # 実ゲーム
.venv\Scripts\python tests\encoder_parity.py <学習用リポジトリ> <SpireHost.exeのフォルダ> <結果のフォルダ>   # 入力の照合
```

**Mac:**

```bash
bash scripts/macos/build.sh --test
uv venv --python 3.12 .venv && uv pip install -p .venv/bin/python -r scripts/requirements.txt
python3 tests/macos/test_scripts.py                       # 導入・更新・削除のスクリプト(仮のフォルダーだけを使う)
.venv/bin/python tests/server_check.py                    # サーバーだけ(models/ にモデルが必要)
.venv/bin/python tests/play_in_game.py ~/sts2-test        # 実ゲーム
```

`play_in_game.py` は、ゲームのコピー(約3GB)をSteamなし・別のセーブ領域で動かします。テスト専用の自動操作MODが実際のボタンで手を指し、コーチがその手を正しく認識したかを照合します。普段のゲームとセーブには触れません。

`encoder_parity.py` は、コーチのC#(`mod/HostSrc` から作ったv0.115.0のSpireHost)と学習に使ったRustエンジン(学習用リポジトリの `third_party/engine/sts2-serve-cal`、WSL上)に同じシードで同じ手を打たせ、局面ごとにSpireNetの入力(32の表と64の語)を比べます。既定は6キャラ×1024戦で、半分がA10スタンダード、半分がDreadです。キャラごとに、違いのあった局面の割合と、多かった違いを表示します。

### 謝辞

このMODは、先行するSlay the SpireのAIである **[AlphaDefect](https://github.com/hmty-CHEN/AlphaDefect-Public)** と **[SpireNet](https://github.com/YuuLuo/SpireNet)** の成果に多くを負っています。SpireNetからはネットワークと入力の実装(`server/spire`)を、[spire-advisor](https://github.com/YuuLuo/spire-advisor) からはゲームの盤面を読み取ってフレームにするコード(`mod/SpireAdvisor`、`mod/HostSrc`、`mod/Shim`)を使わせていただきました(いずれもYuuLuo、MIT)。AIの学習は、こちらで再実装したエンジンとエンコーダーで行いました。そのエンコーダーはこのコードとフレームが互換になるように作ってあり、ゲーム内では spire-advisor のエンコーダー(`mod/HostSrc`)を手を加えずに使うことで、学習時と同じ入力をAIに渡しています。ネットワーク構造はAlphaDefectとSpireNetを参考にしており、重みはSpireNetの6キャラクター分の学習済みモデルを教師として蒸留したものを出発点に、こちらで強化学習を続けたものです。既存のAlphaDefectやSpireNetはキャラクター・設定ごとに別々のモデルですが、このモデルは6キャラクター×2設定(A10とDread)の12パターンすべてを1つでこなします。これらのプロジェクトなしにこのMODは成り立ちませんでした。深く感謝します。

### ライセンス

このレポジトリは [MITライセンス](LICENSE) です。改造・再配布は自由です(著作権表示とライセンス文を残してください)。同梱している spire-advisor と SpireNet のコードも MIT で、それぞれのライセンス文は [third_party_licenses](third_party_licenses/) にあります。

## English

Play the game yourself and see what an AI would do. The AI is the EMA model of a reinforcement-learning run (the final 36-layer network, about 127 million parameters), trained on all six characters at A10 and in Dread. The mod only shows advice; it never clicks.

The mod has only the bare minimum of features: you are encouraged to modify it to suit your own use, and to share your modified versions.

The AI model (update `80312`) is available on Figshare under DOI [10.6084/m9.figshare.35510521.v1](https://doi.org/10.6084/m9.figshare.35510521.v1).

We recommend asking an AI agent such as Codex, "How do I install https://github.com/jkomiyama/sts2_coaching as a mod? Please back up my save files before installing the mod." It can walk you through the steps and run them for you.

### Windows

**Easy install:** download `Sts2Coach-…zip` from [Releases](https://github.com/jkomiyama/sts2_coaching/releases) and unzip it anywhere; close the game and double-click `install.bat`. It downloads the AI's runtime (PyTorch) and the model (about 1 GB) and puts the mod into the game; no .NET SDK or Python is needed. Leave the folder where it is. `update_model.bat` fetches a newer model when there is one, `uninstall.bat` takes the mod out. If the Windows firewall asks about Python, you can leave it blocked: the coach talks to its AI on this PC only (127.0.0.1). Needs Windows, the game at v0.115.0 and about 5 GB of free space; an NVIDIA GPU is used if there is one.

**From the source** (needs also the .NET 9 SDK and Python 3.12 or uv): run these in PowerShell from this folder, each with `powershell -ExecutionPolicy Bypass -File`:

1. `scripts\setup.ps1` (Python environment; `-Cpu` without a GPU)
2. `scripts\fetch_model.ps1` (downloads the model, about 1 GB; run it again later to update)
3. `scripts\build.ps1`
4. `scripts\install.ps1` (`-Uninstall` takes the mod out again)

### Mac

**Easy install:** download `Sts2Coach-…-macos-arm64.zip` from [Releases](https://github.com/jkomiyama/sts2_coaching/releases) and unzip it; close the game, open Terminal, type `bash ` (with the space), drag `install.sh` from the unzipped folder into the window and press Return. It downloads the AI's runtime and the model and puts the mod into the game; no .NET SDK or Python is needed. It takes `--language jpn` (or `eng`, `zhs`, ...) and, if the game is not found, `--game "folder of the game"`. `bash update.sh` fetches a newer model when there is one, `bash uninstall.sh` takes the mod out (`--purge` also removes your settings and logs). Needs Apple silicon (M1 or later), the Steam game at v0.115.0 and about 3 GB of free space; the AI runs on the CPU.

It writes only to the game's `SlayTheSpire2.app/Contents/MacOS/mods/Sts2Coach` and to `~/Library/Application Support/Sts2Coach`. Because the mod's files are inside the app, `codesign --verify` calls the game's signature invalid; the game still starts, and removing the mod restores it. If the mod is gone after an update or repair of the game, run `install.sh` again.

**From the source** (also needs the .NET 9 SDK), in this folder: `bash scripts/macos/build.sh`, then `bash install.sh`.

### Keys and advice

F6 badges, F7 "think first" (advice stays hidden until you have moved), F9 show it now, F8 hide the panel (on a Mac, with `fn` if your keyboard is set so). The panel can be dragged, and its menu has the game's 17 languages. A percentage is how often the AI would choose that move, not the move's chance of winning. The AI does not look ahead (no search): it picks a move from one pass of the network over the current board, so it answers fast but can miss long exact lines.

### Strength of the AI

Win rates of the AI playing on its own: 1,024 runs per cell, 12,288 in all; 95% confidence intervals in brackets.

| Character | A10 | Dread |
|---|---|---|
| Ironclad | 93.1% (91.3–94.5) | 49.2% (46.2–52.3) |
| Silent | 93.7% (92.0–95.0) | 42.5% (39.5–45.5) |
| Defect | 94.6% (93.1–95.9) | 55.0% (51.9–58.0) |
| Regent | 94.9% (93.4–96.1) | 49.8% (46.7–52.9) |
| Necrobinder | 91.1% (89.2–92.7) | 43.4% (40.4–46.4) |
| Fool | 81.4% (78.9–83.7) | 25.5% (22.9–28.2) |
| **All six** | **91.5%** (5,620 / 6,144) | **44.2%** (2,717 / 6,144) |

### Acknowledgements

This mod owes much to **[AlphaDefect](https://github.com/hmty-CHEN/AlphaDefect-Public)** and **[SpireNet](https://github.com/YuuLuo/SpireNet)**, earlier AIs for Slay the Spire. It uses SpireNet's network and input code (`server/spire`), and the code of [spire-advisor](https://github.com/YuuLuo/spire-advisor) that reads the game's board into frames (`mod/SpireAdvisor`, `mod/HostSrc`, `mod/Shim`), both by YuuLuo under the MIT license. The AI was trained on our own reimplementation of the engine and the encoder, whose frames are compatible with this code's, so in the game the spire-advisor encoder (`mod/HostSrc`) is used unmodified to give the AI the same input as in training. The network's architecture follows AlphaDefect and SpireNet, and the weights start from a distillation of SpireNet's six trained character models as teachers, then were trained further with our own reinforcement learning. Where AlphaDefect and SpireNet have a separate model for each character and setting, this one model plays all twelve combinations of the six characters and the two settings (A10 and Dread). This mod would not exist without these projects. Our deep thanks to them.

### License

This repository is under the [MIT License](LICENSE). You are free to modify and redistribute it, keeping the copyright notice and the license text. The bundled spire-advisor and SpireNet code is also MIT; their license texts are in [third_party_licenses](third_party_licenses/).

## 中文

自己玩游戏,同时看到AI会怎么选。AI是强化学习训练的EMA模型(最终的36层网络,约1.27亿参数),用全部六个角色在A10和Dread模式下训练。本MOD只显示建议,不会替你点击。

本MOD只有最基本的功能,欢迎根据自己的需要自由修改,也欢迎发布修改后的MOD。

AI 模型（更新编号 `80312`）已在 Figshare 上公开，DOI 为 [10.6084/m9.figshare.35510521.v1](https://doi.org/10.6084/m9.figshare.35510521.v1)。

建议这样问 Codex 等 AI 智能体：“如何将 https://github.com/jkomiyama/sts2_coaching 作为 MOD 安装？请在安装 MOD 前帮我备份游戏存档。”它可以为你说明安装步骤，也可以直接帮你执行。

### Windows

**简易安装:** 从 [Releases](https://github.com/jkomiyama/sts2_coaching/releases) 下载 `Sts2Coach-…zip` 并解压到任意位置;关闭游戏后双击 `install.bat`。它会自动下载AI的运行环境(PyTorch)和模型(约1GB)并把MOD装进游戏,不需要 .NET SDK 或 Python。解压后的文件夹请不要移动。有新模型时运行 `update_model.bat` 即可更新,`uninstall.bat` 用于卸载。如果 Windows 防火墙询问是否允许 Python,保持阻止即可:本MOD只在本机(127.0.0.1)内与AI通信。需要 Windows、游戏 v0.115.0 和约5GB可用空间;有 NVIDIA 显卡时会自动使用。

**从源码安装**(另需 .NET 9 SDK,以及 Python 3.12 或 uv):在本文件夹中用 PowerShell 依次运行(每条前加 `powershell -ExecutionPolicy Bypass -File`):

1. `scripts\setup.ps1`(Python 环境;没有显卡时加 `-Cpu`)
2. `scripts\fetch_model.ps1`(下载模型,约1GB;以后再次运行即可更新)
3. `scripts\build.ps1`
4. `scripts\install.ps1 -Language zhs`(加 `-Uninstall` 可卸载)

### Mac

**简易安装:** 从 [Releases](https://github.com/jkomiyama/sts2_coaching/releases) 下载 `Sts2Coach-…-macos-arm64.zip` 并解压;关闭游戏,打开“终端”,输入 `bash `(末尾有空格),把解压后文件夹中的 `install.sh` 拖入窗口,然后按回车。它会自动下载AI的运行环境和模型并把MOD装进游戏,不需要 .NET SDK 或 Python。可以加 `--language zhs`;找不到游戏时加 `--game "游戏文件夹"`。有新模型时运行 `bash update.sh` 即可更新,`bash uninstall.sh` 用于卸载(加 `--purge` 会同时删除设置和记录)。需要 Apple 芯片(M1 或更新)、Steam 版游戏 v0.115.0 和约3GB可用空间;AI在CPU上运行。

只会写入游戏的 `SlayTheSpire2.app/Contents/MacOS/mods/Sts2Coach` 和 `~/Library/Application Support/Sts2Coach`。由于MOD的文件位于应用内部,`codesign --verify` 会报告游戏签名无效;游戏仍可启动,卸载后即恢复。如果游戏更新或修复后MOD消失,请重新运行 `install.sh`。

**从源码安装**(另需 .NET 9 SDK):在本文件夹中依次运行 `bash scripts/macos/build.sh` 和 `bash install.sh`。

### 按键与建议

F6 切换标记,F7“先思考”(自己行动之前隐藏建议),F9 立即显示建议,F8 隐藏面板(在Mac上,视键盘设置可能需要同时按 `fn`)。面板可以拖动,右上角的菜单可以切换游戏支持的17种语言。百分比表示AI选择这一步的概率,不是这一步的胜率。AI不做前瞻搜索:只把当前局面送入网络一次就选出一步,因此响应很快,但不擅长需要精确计算长手顺的局面。

### AI的强度

AI自己游玩时的胜率:每格1,024局,共12,288局,括号内为95%置信区间。

| 角色 | A10 | Dread |
|---|---|---|
| Ironclad | 93.1% (91.3–94.5) | 49.2% (46.2–52.3) |
| Silent | 93.7% (92.0–95.0) | 42.5% (39.5–45.5) |
| Defect | 94.6% (93.1–95.9) | 55.0% (51.9–58.0) |
| Regent | 94.9% (93.4–96.1) | 49.8% (46.7–52.9) |
| Necrobinder | 91.1% (89.2–92.7) | 43.4% (40.4–46.4) |
| Fool | 81.4% (78.9–83.7) | 25.5% (22.9–28.2) |
| **六个角色平均** | **91.5%** (5,620胜 / 6,144局) | **44.2%** (2,717胜 / 6,144局) |

### 致谢

本MOD在很大程度上得益于先前的Slay the Spire AI **[AlphaDefect](https://github.com/hmty-CHEN/AlphaDefect-Public)** 和 **[SpireNet](https://github.com/YuuLuo/SpireNet)**。本MOD使用了SpireNet的网络与输入代码(`server/spire`),以及 [spire-advisor](https://github.com/YuuLuo/spire-advisor) 读取游戏局面并生成帧的代码(`mod/SpireAdvisor`、`mod/HostSrc`、`mod/Shim`),均由YuuLuo以MIT许可发布。AI的训练使用的是我们重新实现的引擎和编码器,其生成的帧与这段代码兼容;因此在游戏中原样使用 spire-advisor 的编码器(`mod/HostSrc`),向AI提供与训练时相同的输入。网络结构参考了AlphaDefect和SpireNet,权重以SpireNet六个角色的已训练模型为教师进行蒸馏作为起点,再由我们继续强化学习训练而成。现有的AlphaDefect和SpireNet按角色和设置分别使用不同的模型,而本模型用一个模型处理6个角色×2种设置(A10和Dread)全部12种组合。没有这些项目就没有本MOD。衷心感谢。

### 许可证

本仓库采用 [MIT许可证](LICENSE)。可以自由修改和再发布(请保留版权声明和许可证文本)。附带的 spire-advisor 和 SpireNet 代码同样为MIT许可,其许可证文本见 [third_party_licenses](third_party_licenses/)。
