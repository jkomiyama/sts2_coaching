# AI Coach — Slay the Spire 2 の対人コーチングMOD

[English](#english) · [中文](#中文)

自分でプレイしながら、AIの意見を画面で見られるMODです。AIは強化学習で学習したEMAモデル(最終版の36層、約1.27億パラメーター)で、6キャラクターすべて、A10とDreadで学習しています。**MODは見せるだけで、クリックも自動プレイもしません。**

- 選択のたびに、AIが選ぶ手と確率をパネルに出し、上位3手をカードやボタンの上にも表示します。
- 勝率、戦闘後のHP、残り階数の予測を出します。
- あなたの手をAIの手と比べ、一致率を数えます。ランが終わると、差が大きかった5つの選択を並べます。
- 対象は戦闘、マップ、報酬、カード選択、イベント、ショップ、休憩、宝箱です。マルチプレイには対応していません。
- ゲームと同じ17言語で表示できます。

改造したMODの配布も歓迎です。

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

必要なもの: Windows、ゲーム本体 v0.115.0、インターネット接続、空き容量 約5GB。.NET SDK や Python は要りません。NVIDIAのGPUがあれば使い、なければCPUで動きます。

1. [Releases](https://github.com/jkomiyama/sts2_coaching/releases) から `Sts2Coach-…zip` をダウンロードし、好きな場所に展開します。
2. ゲームを閉じて、展開したフォルダーの `install.bat` をダブルクリックします。AIの実行環境(PyTorch)とモデル(約1GB)を自動でダウンロードし、MODをゲームに入れます。初回は数分〜十数分かかります。
3. 普通にゲームを起動します。MODを読み込むか聞かれたら許可してください。

初回にWindowsのファイアウォールが「Python の一部の機能をブロックしました」と聞いてきたら、ブロックしたままでかまいません。AIとの通信はこのPCの中だけ(127.0.0.1)で、外からの接続は要りません。

展開したフォルダーはAIが使うので、消したり動かしたりしないでください(動かしたら `install.bat` をもう一度実行します)。外すときは `uninstall.bat` です。

### 開発者向け(ソースから)

必要なもの: 上に加えて .NET 9 SDK、Python 3.12(または [uv](https://docs.astral.sh/uv/))。PowerShellで、このフォルダーから順に実行します。

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1                                    # Python環境(約4GB)。GPUなしは -Cpu
powershell -ExecutionPolicy Bypass -File scripts\fetch_model.ps1                              # モデル(約1GB)をダウンロード
powershell -ExecutionPolicy Bypass -File scripts\build.ps1                                    # MODのビルド
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Language jpn                    # ゲームの mods\Sts2Coach へ導入
```

あとは普通にゲームを起動します。AIはゲームと一緒に起動し、一緒に終了します。このフォルダーはMODが使うので、動かしたら `install.ps1` をもう一度実行してください。外すときは `install.ps1 -Uninstall` です。

| キー | 動作 |
|---|---|
| F6 | カードやボタンの上の表示を切り替える |
| F7 | 「先に考える」モード。自分で指すまで助言を隠す |
| F9 | 隠した助言を今だけ見る |
| F8 | パネルを隠す・戻す |

パネルはドラッグで動かせます。言語は右上のメニューで変わります。`Auto` はゲームの言語に合わせます。カードや敵の名前は、いつもゲームの言語で出ます。

### 戦闘の先読み

パネルの「先読み」で対象を選びます。初期設定はオフです。戦闘中でも変更でき、次の起動時にも設定が残ります。

| 設定 | 対象 |
|---|---|
| ボスのみ | 各層のボス戦 |
| ボスとエリート | 各層のボス戦とエリート戦 |
| 全部の敵 | 通常戦も含むすべての戦闘 |

対象の戦闘では、同じカードをまとめた後の候補が複数あり、最有力手の確率が90%未満のときに先読みします。戦闘中のカード選択にも対応します。報酬やマップなどの選択には通常の推論を使います。

[AlphaDefect 論文の付録 A.2](https://arxiv.org/pdf/2611.31076#page=29) の情報集合木探索を使います。上位4手までを共通の乱数条件で比較し、最大32回のシミュレーションを段階的に割り当てます。4回以上試した手のうち、`log(事前確率) + 平均評価 / 0.06` が最大の手を先頭に表示します。評価はこのモデルの学習時の報酬尺度に合わせています。**表示の％は先読み前の確率**なので、1位の確率が2位より小さい場合があります。

先読みには通常より時間がかかります。PC内の別プロセスで、部屋に入った時点のセーブとその後の操作から盤面を再現します。実際の盤面との一致を確認し、未知の山札の順番と乱数を引き直してから候補手を試します。セーブと操作履歴はPC内でのみ処理します。再現できないときや制限時間を超えたときは、通常の助言に戻ります。

### モデルの更新

`update_model.bat`(ソースからなら `scripts\fetch_model.ps1`)を実行すると、公開しているモデルが新しくなっていれば取り直します。ゲームは開いたままでよく、次の起動から新しいモデルを使います。ダウンロード先は GitHub 上の `model_source.json` で管理しているので、リンクが変わっても配布し直す必要はありません。新しいモデルが今のコードで読めない(ネットワークの作りが変わった)ときは今のモデルを残し、新しいリリースのダウンロードを案内します。`-ModelUrl` と `-InfoUrl` で別のリンクも指定できます。学習サーバーから直接取るときは `-Server root@<アドレス> -Port <ポート> -Folder <チェックポイントのフォルダー>` を付けます(次からは引数なしで同じサーバーから取ります)。サイズと読み込みを確かめてから置き換えるので、壊れたファイルや読めないモデルのときは、今のモデルが残ります。

### リリースとモデル更新(配布する人向け)

- `scripts\make_release.ps1` で `dist\release\Sts2Coach-<MODの版>-game<ゲームの版>.zip` ができます。これを GitHub Releases に載せます。DLLはゲームの版に合わせてビルドされるので、ゲームが更新されたら作り直して新しいリリースを出します。
- モデルだけを新しくするときは、Dropbox の同じファイル(`coach-latest-ema.pt` と `.json`)を上書きします。共有リンクはそのままなので、利用者は `update_model.bat` で受け取れます。リンクが変わったら `model_source.json` を書き換えてプッシュします。
- ネットワークの作りが変わったモデルは、`server` のコードを合わせたうえで新しいリリースとして出します。

### 設定と記録

`%LOCALAPPDATA%\Sts2Coach` にあります。

- `Sts2Coach.config.json`: 言語、キー、表示する手の数、パネルの大きさ(`hud_scale`)、`device`(`auto`、`cuda:0`、`cpu` など)、先読み(`lookahead` は `off`、`boss`、`elite`、`all`)
- `decisions-日付.jsonl`: すべての選択と、あなたの手、AIの上位5手
- `coach.log`、`server.log`: 動かないときに見るログ

## 助言の読み方

- 確率は「AIがその手を選ぶ割合」で、「その手の勝率」ではありません。
- 先読みがオフのときは、今の盤面をネットワークに1回通して手を選びます。上の勝率表も先読みなしの結果です。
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
| `search` | C#の先読み処理。別プロセスで [SpireNet の SpireHost](https://github.com/YuuLuo/SpireNet/tree/192d5c650e8156481db515c67fc5fa182e6c7a13/host) をヘッドレスで実行 |
| `server` | 推論サーバー。`server/spire` は [SpireNet](third_party_licenses/spirenet.LICENSE)(MIT) |
| `tests` | 下のテスト |

ソースからの初回ビルド時に `scripts/search.ps1` が指定版の SpireNet を取得し、SHA-256を確認してビルドします。`sts2.dll` は各自のゲームのインストール先から読み込みます。参照用DLLを含めゲーム本体は配布ZIPに含めません。ゲームを移動した場合は再インストールしてください。

### テスト

```powershell
.venv\Scripts\python tests\server_check.py                                # サーバーだけ
scripts\build.ps1 -Test; .venv\Scripts\python tests\play_in_game.py C:\sts2-test   # 実ゲーム
.venv\Scripts\python tests\encoder_parity.py <学習用リポジトリ> <SpireHost.exeのフォルダ> <結果のフォルダ>   # 入力の照合
```

`play_in_game.py` は、ゲームのコピー(約3GB)をSteamなし・別のセーブ領域で動かします。テスト専用の自動操作MODが実際のボタンで手を指し、コーチがその手を正しく認識したかを照合します。普段のゲームとセーブには触れません。

[先読みの実機検証と49,152ランの勝率比較](https://github.com/jkomiyama/sts2_coaching/blob/search/tests/benchmark/VALIDATION.md)と[勝率比較の手順](https://github.com/jkomiyama/sts2_coaching/blob/search/tests/benchmark/README.md)を掲載しています。

先読みの動作テストは、通常戦7回、エリート戦2回、ボス戦1回を6キャラのA10とDreadで行います。テスト用のマップと初期HPを使い、3つの設定をメニューから切り替えます。勝率の測定には使えません。

```powershell
dotnet run --project tests\search -c Release
scripts\build.ps1 -Test
.venv\Scripts\python tests\play_in_game.py C:\sts2-test --combat-matrix --characters IRONCLAD,SILENT,DEFECT,REGENT,NECROBINDER,FOOL --mode both --hp 300 --time-scale 5 --shots 0 --seconds 1200 --name matrix
.venv\Scripts\python tests\combat_matrix.py C:\sts2-test\out\matrix --output C:\sts2-test\matrix.json
```

盤面の再現テストは、通常マップと通常の初期HPで6キャラ×2難度×10シードを勝利か敗北まで進めます。描画を止めた実ゲームでコーチの推奨手を選び、別のC#プロセスで部屋のセーブから操作を再生します。既定ではボス戦で先読みします。`--scope` で `boss`、`elite`、`all`、`audit`（先読みなし）を選べます。どの設定でも、戦闘中にコーチが受け取るすべての局面を照合します。通常は探索を省略する高確率の手も含みます。演出中のレリックはコピー上でゲームの表示更新処理を呼び、演出終了時のカウンターと発動状態を比較します。ゲームの終了履歴にある戦闘と照合ログの階・部屋の種類が一致することも確認します。

```powershell
.venv\Scripts\python tests\play_in_game.py C:\sts2-test --install-only
.venv\Scripts\python tests\replay_runs.py C:\sts2-test --jobs 4 --count 120
```

中断したランは完走数に含めません。同じシードを再試験するときは `--start 4 --count 1 --name retry` のように、0始まりのラン番号と新しい保存名を指定します。不一致のときは各ランの `checks.jsonl` に該当箇所と手順番号を記録します。`diff-*.z` はテスト用のセーブと操作履歴、`diff-*.bin` は実機の観測データです。テストの作業フォルダーは公開しないでください。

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

**Easy install:** download `Sts2Coach-…zip` from [Releases](https://github.com/jkomiyama/sts2_coaching/releases) and unzip it anywhere; close the game and double-click `install.bat`. It downloads the AI's runtime (PyTorch) and the model (about 1 GB) and puts the mod into the game; no .NET SDK or Python is needed. Leave the folder where it is. `update_model.bat` fetches a newer model when there is one, `uninstall.bat` takes the mod out. If the Windows firewall asks about Python, you can leave it blocked: the coach talks to its AI on this PC only (127.0.0.1). Needs Windows, the game at v0.115.0 and about 5 GB of free space; an NVIDIA GPU is used if there is one.

**From the source** (needs also the .NET 9 SDK and Python 3.12 or uv): run these in PowerShell from this folder, each with `powershell -ExecutionPolicy Bypass -File`:

1. `scripts\setup.ps1` (Python environment; `-Cpu` without a GPU)
2. `scripts\fetch_model.ps1` (downloads the model, about 1 GB; run it again later to update)
3. `scripts\build.ps1`
4. `scripts\install.ps1` (`-Uninstall` takes the mod out again)

F6 badges, F7 "think first" (advice stays hidden until you have moved), F9 show it now, F8 hide the panel. The panel can be dragged, and its menu has the game's 17 languages.

**Lookahead** is off by default. Choose **Bosses only**, **Bosses and elites** or **All enemies** in the panel. For uncertain combat decisions (top probability below 90%), a separate C# process runs [AlphaDefect's information-set tree search](https://arxiv.org/pdf/2611.31076#page=29) with up to 32 simulations. It replays the room locally using your installed game and resamples hidden information. The coach falls back to standard advice on a mismatch or timeout. Percentages show the policy before search, so the recommended move may have a lower percentage. The win rates below are for play without search.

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

**简易安装:** 从 [Releases](https://github.com/jkomiyama/sts2_coaching/releases) 下载 `Sts2Coach-…zip` 并解压到任意位置;关闭游戏后双击 `install.bat`。它会自动下载AI的运行环境(PyTorch)和模型(约1GB)并把MOD装进游戏,不需要 .NET SDK 或 Python。解压后的文件夹请不要移动。有新模型时运行 `update_model.bat` 即可更新,`uninstall.bat` 用于卸载。如果 Windows 防火墙询问是否允许 Python,保持阻止即可:本MOD只在本机(127.0.0.1)内与AI通信。需要 Windows、游戏 v0.115.0 和约5GB可用空间;有 NVIDIA 显卡时会自动使用。

**从源码安装**(另需 .NET 9 SDK,以及 Python 3.12 或 uv):在本文件夹中用 PowerShell 依次运行(每条前加 `powershell -ExecutionPolicy Bypass -File`):

1. `scripts\setup.ps1`(Python 环境;没有显卡时加 `-Cpu`)
2. `scripts\fetch_model.ps1`(下载模型,约1GB;以后再次运行即可更新)
3. `scripts\build.ps1`
4. `scripts\install.ps1 -Language zhs`(加 `-Uninstall` 可卸载)

F6 切换标记,F7“先思考”(自己行动之前隐藏建议),F9 立即显示建议,F8 隐藏面板。面板可以拖动,右上角的菜单可以切换游戏支持的17种语言。

面板中的**预判**默认关闭，可选“仅首领”“首领和精英”或“所有敌人”。在战斗中，当首选动作的概率低于90%时，独立的 C# 进程会在本机用已安装的游戏还原局面，重新采样隐藏信息，按 [AlphaDefect 论文附录 A.2](https://arxiv.org/pdf/2611.31076#page=29) 的信息集树搜索方法进行最多32次模拟。局面不匹配或超时时会恢复常规建议。百分比表示搜索前的策略概率，因此推荐动作的百分比可能低于其他动作。下方胜率为关闭预判时的结果。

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
