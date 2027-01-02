# 先読みの勝率比較

[ゲーム本体での動作確認と公開モデルの49,152ランの集計（2027年1月2日）](VALIDATION.md)

[公開モデル 80,312](https://doi.org/10.6084/m9.figshare.35510521.v1) の `coach-latest-ema.pt` を用いる。配布ファイルの SHA-256 を起動時に検査する。ゲームはインストール済みの v0.115.0 を使用し、普段のセーブや Steam には接続しない。

## 実行手順

リポジトリのルートでビルドする。テスト用の実行ファイルは `dist/bench` に出力し、配布用の先読みプロセスとは分けている。

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build.ps1
powershell -ExecutionPolicy Bypass -File tests/benchmark/build.ps1
.venv\Scripts\python tests/benchmark/test_report.py
```

2台のGPUを使う場合は、以下のコマンドを別々の PowerShell で実行する。各プロセスは GPU 上のモデルを並列ランで共有する。GPU が1台なら `--shards 1 --shard 0` のみ実行する。CPUとメモリに余裕がなければ `--hosts` と `--workers` を下げる。ホスト数にはワーカー数の倍数を指定する。1ホストでゲーム用と探索用の最大2プロセスを使用する。

```powershell
.venv\Scripts\python tests/benchmark/compare.py runs/panel --model runs/compare80312/model/coach-latest-ema.pt --games 1024 --shards 2 --shard 0 --device cuda:0 --hosts 224 --workers 14
.venv\Scripts\python tests/benchmark/compare.py runs/panel --model runs/compare80312/model/coach-latest-ema.pt --games 1024 --shards 2 --shard 1 --device cuda:1 --hosts 160 --workers 10
```

同じフォルダーと設定でもう一度実行すると、記録済みのランを飛ばす。同じシャードのプロセスは重複起動しない。中断した試行を示す `errors-*.jsonl` は勝率の母数に含めず、同じ条件で再実行する。全件の結果が揃ったときだけ最終レポートを書き出す。

```powershell
.venv\Scripts\python tests/benchmark/report.py runs/panel --partial
.venv\Scripts\python tests/benchmark/report.py runs/panel
```

通常は未完のランが1件でもあれば最終集計しない。例外として、ほかの全ランの終了を期限にすると決めた特定の1件が、その時点でまだ実行中の場合のみ、`--timeout SEED CHARACTER MODE SCOPE` で時間切れ負けとして別記できる。指定した条件以外に未完のランがある場合や、指定したランが既に終了した場合はエラーになる。ゲームの記録は書き換えず、時間切れの1件は探索回数などの集計から除く。実行失敗の代わりには使わない。

## 比較条件

- 4設定 × 6キャラ × A10 Standard と Dread × 1,024シード。全設定、全キャラ、両難度で共通の12文字のゲームシードを使う。
- C# のゲームコードを SpireHost で実行。MODの画面操作や描画にかかる時間は評価しない。通常のHPとマップで開始し、最終勝利を1勝とする。従来の勝率測定と同じく6,000手の上限に達したランは敗北に数え、件数も記録する。
- オフでも同じカードの候補をまとめてから手を選ぶ。全設定で同じネットワーク、入力形式、ループ防止処理を使う。従来の README の表は基準値として流用しない。
- C# の探索木、再現処理、手の選定ロジックはコーチと共有。テスト版は同じ公開盤面で共通の乱数列を使い、GPUの待ち時間を見込んで探索制限時間を300秒に延長。探索中の同一入力の評価だけを再利用する。
- 盤面不一致などで探索できない場合はMODと同じ通常推薦で続行し、ランの勝敗、発生回数、原因を記録する。再現用に該当ランの最初の失敗の入力をローカルに保存する。探索成功だけに絞ると、特定の戦闘やレリックのあるランが集計から落ちてしまう。
- 途中集計は全条件が完了した連続するシードのみを使用する。設定間の勝率差は同一キャラ・難度・シードで対応付け、キャラや難度をまとめた統計でもシード内の相関を考慮する。
