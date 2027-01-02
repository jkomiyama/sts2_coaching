"""Check the fixed seed panel, then report paired win-rate differences by setting."""
import argparse
import collections
import csv
import json
from pathlib import Path

import numpy as np

from compare import CHARS, MODES, SCOPES, MODEL_SHA, completed, seeds

LABELS = dict(off="オフ", boss="ボスのみ", elite="ボスとエリート", all="全部の敵")


def validate(rows, panel):
    for (k, char, mode, scope), r in rows.items():
        assert char in CHARS and mode in MODES and scope in SCOPES
        assert 0 <= k < len(panel) and panel[k] == r["seed"]
        assert r["dread"] == (mode == "Dread")
        assert r["end"] in ("Win", "Loss", "max_policy_decisions")
        assert r["win"] == (r["end"] == "Win")
        assert r["end"] != "max_policy_decisions" or r["decisions"] == 6000
        s = collections.Counter(r["stats"])
        assert 31*s["searched"] <= s["simulations"] <= 32*s["searched"]
        assert 0 <= s["changed"] <= s["searched"]
        expected = {"off": 0, "boss": s["Boss"], "elite": s["Boss"] + s["Elite"],
                    "all": s["Boss"] + s["Elite"] + s["Monster"]}
        assert 0 <= s["replay_mismatch"] <= s["fallback"]
        assert s["fallback"] == sum(count for name, count in s.items() if name.startswith("failure: "))
        assert s["searched"] + s["skipped"] + s["fallback"] == expected[scope], (k, char, mode, scope, s)


def compare(rows, keys, scope, baseline="off"):
    # One independent unit per seed. Average the differences over the cells on
    # that seed before computing uncertainty, so the aggregate keeps clustering.
    off = [rows[k + (baseline,)] for k in keys]
    played = [rows[k + (scope,)] for k in keys]
    diff = np.array([int(b["win"]) - int(a["win"]) for a, b in zip(off, played)])
    by_seed = collections.defaultdict(list)
    for key, d in zip(keys, diff):
        by_seed[key[0]].append(d)
    means = np.array([np.mean(ds) for ds in by_seed.values()])
    assert len({len(ds) for ds in by_seed.values()}) == 1
    wins = sum(r["win"] for r in played)
    change = 100 * diff.mean()
    margin = 196 * means.std(ddof=1) / np.sqrt(len(means)) if len(means) > 1 else None
    s = collections.Counter()
    for r in played:
        s.update(r["stats"])
    return dict(scope=scope, baseline=baseline, games=len(keys), wins=wins, pct=100 * wins / len(keys),
                gain_pp=change, lower_pp=None if margin is None else change-margin,
                upper_pp=None if margin is None else change+margin,
                improved=int(sum(diff == 1)), worsened=int(sum(diff == -1)),
                cap=sum(r["end"] == "max_policy_decisions" for r in played),
                timeouts=sum(r["end"] == "wall_timeout" for r in played),
                decisions=sum(r["decisions"] for r in played if r["end"] != "wall_timeout"), skipped=s["skipped"],
                searches=s["searched"], simulations=s["simulations"], changed=s["changed"],
                leaves=s["leaves"], fallback=s["fallback"], replay_mismatch=s["replay_mismatch"],
                fallback_games=sum(bool(r["stats"].get("fallback")) for r in played))


def complete_prefix(rows, games):
    return next((k for k in range(games) if any((k, c, m, s) not in rows
                 for c in CHARS for m in MODES for s in SCOPES)), games)


def make_report(out, games, partial=False, timeout=None):
    rows = completed(out)
    panel = seeds(games)
    validate(rows, panel)
    needed = len(CHARS)*len(MODES)*len(SCOPES)*games
    counts = collections.Counter(key[3] for key in rows)
    print(f"{len(rows):,}/{needed:,}", dict(counts))
    # A run still in progress at a declared cutoff may be scored separately.
    # Never write this into a game log or infer a timeout from a missing row.
    if timeout is not None:
        seed, char, mode, scope = timeout
        key = panel.index(seed), char, mode, scope
        if (partial or len(rows) != needed - 1 or key in rows or
                char not in CHARS or mode not in MODES or scope not in SCOPES):
            raise ValueError("the named timeout must be the sole outstanding run of the final panel")
        rows[key] = dict(win=False, end="wall_timeout", stats={})
        print("scored separately as a timeout loss:", *timeout)
    prefix = complete_prefix(rows, games)
    print("complete leading seeds per cell:", prefix)
    if not prefix or (prefix < games and not partial):
        return
    title = "report" if prefix == games else "interim"
    groups = [("ALL", "ALL", CHARS, MODES)]
    groups += [("ALL", m, CHARS, [m]) for m in MODES]
    groups += [(c, m, [c], [m]) for c in CHARS for m in MODES]
    results, adjacent = [], []
    for char, mode, chars, modes in groups:
        keys = [(k, c, m) for k in range(prefix) for c in chars for m in modes]
        for s in SCOPES:
            results.append(dict(character=char, mode=mode, **compare(rows, keys, s)))
        for a, b in zip(SCOPES, SCOPES[1:]):
            adjacent.append(dict(character=char, mode=mode, **compare(rows, keys, b, baseline=a)))
    with (out / (title + ".csv")).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=results[0])
        w.writeheader()
        w.writerows(results)
    with (out / (title + "-pairs.csv")).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["k", "seed", "character", "mode", *SCOPES])
        for k in range(prefix):
            for char in CHARS:
                for mode in MODES:
                    w.writerow([k, panel[k], char, mode, *(rows[k, char, mode, s]["end"] for s in SCOPES)])
    (out / (title + ".json")).write_text(json.dumps(dict(model=80312, sha256=MODEL_SHA,
        seeds=prefix, requested=games, timeout=timeout, results=results, adjacent=adjacent), indent=2), encoding="utf-8")
    lines = ["# 先読み設定とランの勝率" + ("（途中経過）" if prefix < games else ""), "",
             f"公開モデル 80,312。6キャラ、A10 Standard と Dread、4設定で共通の{prefix:,}シードを使用。合計{48*prefix:,}ラン。", "",
             "## 全体と難度別", "",
             "| 難度 | 設定 | 勝利 / ラン | 勝率 | オフとの差 | 差の95%信頼区間 | 敗→勝 | 勝→敗 |",
             "|---|---|---:|---:|---:|---:|---:|---:|"]
    for r in results[:12]:
        base = r["scope"] == "off"
        interval = "—" if base or r["lower_pp"] is None else f"{r['lower_pp']:+.2f} ～ {r['upper_pp']:+.2f}"
        delta = "—" if base else f"{r['gain_pp']:+.2f}"
        lines.append(f"| {r['mode']} | {LABELS[r['scope']]} | {r['wins']:,} / {r['games']:,} | "
                     f"{r['pct']:.2f}% | {delta} | {interval} | {r['improved']} | {r['worsened']} |")
    lines.extend(["", "## 探索対象を広げたときの差", "",
                  "各欄は勝率差とその95%信頼区間（パーセントポイント）。", "",
                  "| 変更 | 全体 | Standard | Dread |", "|---|---:|---:|---:|"])
    for i in range(3):
        change = f"{LABELS[SCOPES[i]]} → {LABELS[SCOPES[i+1]]}"
        delta = [f"{r['gain_pp']:+.2f}" + ("" if r["lower_pp"] is None else
                 f" ({r['lower_pp']:+.2f} ～ {r['upper_pp']:+.2f})") for r in adjacent[i:9:3]]
        lines.append(f"| {change} | " + " | ".join(delta) + " |")
    lines.extend(["", "## キャラクター別", "", "括弧内はオフとの勝率差（パーセントポイント）。", "",
                  "| キャラ | 難度 | オフ | ボスのみ | ボスとエリート | 全部の敵 |",
                  "|---|---|---:|---:|---:|---:|"])
    for i in range(12, len(results), 4):
        r = results[i]
        cols = [f"{a['pct']:.2f}% ({a['gain_pp']:+.2f})" for a in results[i+1:i+4]]
        lines.append(f"| {r['character']} | {r['mode']} | {r['pct']:.2f}% | " + " | ".join(cols) + " |")
    lines.extend(["", "## 探索の内訳", "",
        "| 設定 | 1ラン平均の探索回数 | 探索で手が変わった回数 / 探索回数 | 変更率 | 1ラン平均の追加推論回数 | 6,000手到達 |",
        "|---|---:|---:|---:|---:|---:|"])
    for r in results[:4]:
        rate = f"{100 * r['changed'] / r['searches']:.2f}%" if r['searches'] else "—"
        finished = r["games"] - r["timeouts"]
        lines.append(f"| {LABELS[r['scope']]} | {r['searches']/finished:.1f} | "
                     f"{r['changed']:,} / {r['searches']:,} | {rate} | "
                     f"{r['leaves']/finished:.1f} | {r['cap']:,} |")
    lines.extend(["", "## 通常の推薦に戻った局面", "",
        "| 設定 | 該当ラン | 該当局面 | うち盤面不一致・手順ずれ |",
        "|---|---:|---:|---:|"])
    for r in results[:4]:
        lines.append(f"| {LABELS[r['scope']]} | {r['fallback_games']:,} | {r['fallback']:,} | {r['replay_mismatch']:,} |")
    if timeout is not None:
        seed, char, mode, scope = timeout
        lines[4:4] = [f"**時間切れ負け 1件**　ほかの{needed-1:,}ランの終了時点で "
                      f"{char} / {mode} / {LABELS[scope]} / `{seed}` が継続中だったため、"
                      "勝率には敗北として含めた。シード別CSVでは `wall_timeout` と記録し、"
                      "探索回数と通常推薦への切り替えの集計からは除いた。"
                      f"この1件が勝利だった場合、同設定の全体勝率は{100/(12*games):.4f}ポイント高くなる。", ""]
    lines.extend(["", "## 測定条件", "",
        "- Slay the Spire 2 v0.115.0 のゲームコードをローカルの C# SpireHost でヘッドレス実行。通常マップと初期HPを使用。画面操作や描画の速度は評価していない。",
        "- 同じ手の候補をまとめてから各設定でコーチの先頭の手を選択。探索は同一の公開盤面で共通のシミュレーション乱数を使用。並列測定時の待ち時間に合わせ、探索プロセスの制限時間を300秒に変更した。",
        "- 勝率差の単位はパーセントポイント。敗→勝と勝→敗はオフと比較した同一キャラ・難度・シードの勝敗変化。信頼区間は同じシード内の差を平均し、シード間の標準誤差から正規近似で算出。多重比較の補正はしていない。",
        "- 先読みプロセスが探索不可を返した局面では、MODと同じく通常の推薦を採用してランを継続。確率90%以上などの規定による探索省略は上表に含めていない。",
        "- 選択回数が6,000回に達したランは従来の勝率テストと同様に敗北に計上。実行エラーは敗北に数えず、同じシードで再試行。途中集計には全条件が終了した先頭からの連続したシードのみ使用。", "",
        f"[設定別の詳細]({title}.csv) ・ [同じシードでの勝敗一覧]({title}-pairs.csv)"])
    (out / (title + ".md")).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--games", type=int, default=1024)
    p.add_argument("--partial", action="store_true")
    p.add_argument("--timeout", nargs=4, metavar=("SEED", "CHARACTER", "MODE", "SCOPE"),
                   help="score one run still in progress at the panel cutoff as a timeout loss")
    a = p.parse_args()
    make_report(a.out, a.games, a.partial, a.timeout)
