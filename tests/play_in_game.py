"""Tests the mod inside the real game: python tests/play_in_game.py <work folder> [options]

Plays runs in a COPY of the game (made in the work folder on the first call, about 3 GB) with only this mod and the test driver
(tests/game_driver) in it, without Steam and with its own data folder: the installed game, its saves and its mods are not touched.
The driver answers each decision through the game's own buttons; afterwards the moves it made are compared with the moves the coach
recognized. Build both mods first (scripts/build.ps1 -Test).
"""
import argparse, collections, json, os, pathlib, shutil, subprocess, sys, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
GAME = pathlib.Path(r"C:\Program Files (x86)\Steam\steamapps\common\Slay the Spire 2")


def install(mods, others=()):
    shutil.rmtree(mods, ignore_errors=True)
    coach = mods / "Sts2Coach"
    (coach / "vocab").mkdir(parents=True)
    for f in (ROOT / "mod/bin/Release/net9.0/Sts2Coach.dll", ROOT / "mod/Sts2Coach.json"): shutil.copy(f, coach)
    for f in ("vocab.json", "catalog.json", "fair-localization-eng.json"): shutil.copy(ROOT / "vocab" / f, coach / "vocab")
    (coach / "server_dir.txt").write_text(str(ROOT), encoding="utf-8")
    for m in others: shutil.copytree(m, mods / m.name)
    test = mods / "CoachTest"
    test.mkdir()
    for f in (ROOT / "tests/game_driver/bin/Release/net9.0/CoachTest.dll", ROOT / "tests/game_driver/CoachTest.json"): shutil.copy(f, test)


def prepare(work, args):
    game = work / "game"
    if not (game / "SlayTheSpire2.exe").exists():
        print("copying the game ...", flush=True)
        shutil.copytree(args.game, game, ignore=shutil.ignore_patterns("mods"), dirs_exist_ok=True)
    if not args.installed: install(game / "mods", args.with_mods)
    out = work / "out" / args.name
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    data = out / "appdata"
    account = data / "SlayTheSpire2" / "default" / "1"
    account.mkdir(parents=True)
    w, h = map(int, args.window.split("x"))
    settings = {"schema_version": 8, "language": args.game_language, "fullscreen": False, "window_size": {"X": w, "Y": h}, "window_position": {"X": args.x, "Y": 60},
                "resize_windows": True, "seen_ea_disclaimer": True, "skip_intro_logo": True, "volume_master": 0.0, "limit_fps_in_background": False, "fps_limit": 60,
                "mod_settings": {"mods_enabled": True, "mod_list": [{"id": i, "is_enabled": True, "source": "mods_directory"} for i in ("Sts2Coach", "CoachTest")]}}
    (account / "settings.save").write_text(json.dumps(settings), encoding="utf-8")
    coach_data = out / "coach"
    coach_data.mkdir()
    config = {"device": args.device, "dump_frames": args.dump_frames, "server_dir": args.server_dir, "lookahead": args.lookahead}
    (coach_data / "Sts2Coach.config.json").write_text(json.dumps(config), encoding="utf-8")
    runs = [dict(character=c, seed=f"{args.seed}{i}", dread=d, seconds=args.seconds, other=args.other, language=args.language, hp=args.hp)
            for i, (c, d) in enumerate((c, d) for c in args.characters.split(",") for d in {"standard": [False], "dread": [True], "both": [False, True]}[args.mode])]
    if args.resume: runs = [x for r in runs for x in (r, dict(r, resume=True))]
    if args.keys: runs = [dict(r, keys=True) for r in runs]
    if args.back: runs = [dict(r, back=True) for r in runs]
    plan = {"time_scale": args.time_scale, "shots_per_kind": args.shots, "runs": runs}
    if args.languages: plan["languages"] = args.languages.split(",")
    if args.panel: plan["panel"] = True
    if args.combat_matrix: plan["combat_matrix"] = True
    if getattr(args, "full_run", False): plan.update(full_run=True, render=True)
    (out / "plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
    return game, out, data, coach_data


def report(out, coach_data):
    driver = [json.loads(l) for l in (out / "driver.jsonl").read_text(encoding="utf-8").splitlines()] if (out / "driver.jsonl").exists() else []
    logged = [json.loads(l) for f in sorted(coach_data.glob("decisions-*.jsonl")) for l in f.read_text(encoding="utf-8").splitlines()]
    runs = list(dict.fromkeys(l["run"] for l in logged))
    said = {(runs.index(l["run"]) + 1, l["step"]): l for l in logged}
    good, bad, kinds = 0, [], collections.Counter()
    # A click the game did not take (e.g. while Neow is still talking after a lost run) is tried again, maybe with another
    # move: only the last move the driver made at a decision is the one the coach can have seen.
    last = {(m["run"], m["step"]): i for i, m in enumerate(driver) if m["what"] == "move"}
    for i, m in enumerate(driver):
        if m["what"] != "move" or last[(m["run"], m["step"])] != i: continue
        kinds[m["kind"]] += 1
        l = said.get((m["run"], m["step"]))
        if l and l["you"] == m["label"]: good += 1
        else: bad.append((m["run"], m["step"], m["kind"], m["verb"], m["label"], "said: " + str(l and l["you"])))
    print("decisions answered:", dict(kinds))
    print(f"the coach recognized {good} of {good + len(bad)} moves")
    for b in bad[:40]: print("  not recognized:", *b)
    for m in driver:
        if m["what"] in ("error", "stuck", "click failed", "end", "no shot", "quit", "coach", "start", "key", "dragged"): print(" ", {k: v for k, v in m.items()})
    log = (coach_data / "coach.log").read_text(encoding="utf-8").splitlines() if (coach_data / "coach.log").exists() else ["no coach.log"]
    trouble = [l for l in log if "ERROR" in l or "WARN" in l or "unknown to the AI" in l]
    print(f"coach.log: {len(log)} lines, {len(trouble)} with trouble")
    for l in trouble[:30]: print("  " + l[:400])
    return not bad and not trouble and bool(good)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser()
    p.add_argument("work", type=pathlib.Path)
    p.add_argument("--name", default="test")
    p.add_argument("--install-only", action="store_true", help="put the mods into the copy of the game and stop")
    p.add_argument("--installed", action="store_true", help="the mods are in the copy already (to run several tests side by side)")
    p.add_argument("--with-mods", type=pathlib.Path, nargs="*", default=[], help="folders of other mods to copy into the copy of the game, too")
    p.add_argument("--server-dir", default="", help="another folder with the AI's files (one that does not exist: to see what the player is told)")
    p.add_argument("--game", type=pathlib.Path, default=GAME)
    p.add_argument("--characters", default="IRONCLAD", help="comma-separated: IRONCLAD SILENT DEFECT REGENT NECROBINDER FOOL")
    p.add_argument("--mode", default="standard", choices=["standard", "dread", "both"])
    p.add_argument("--seed", default="COACH")
    p.add_argument("--seconds", type=float, default=60, help="per run")
    p.add_argument("--other", type=float, default=0.0, help="share of the decisions answered with another move than the AI's first choice")
    p.add_argument("--back", action="store_true", help="now and then look at the map in a fight, and go back to rewards that were left")
    p.add_argument("--resume", action="store_true", help="after each run back to the main menu, and on with Continue")
    p.add_argument("--keys", action="store_true", help="try the coach's keys, its fold button and its dragging in the first fight")
    p.add_argument("--hp", type=int, default=0, help="start with this many HP")
    p.add_argument("--time-scale", type=float, default=2)
    p.add_argument("--language", default="auto", help="the coach's language")
    p.add_argument("--languages", default="", help="more languages for pictures of the first fight and card reward")
    p.add_argument("--game-language", default="eng")
    p.add_argument("--shots", type=int, default=1, help="pictures per kind of decision")
    p.add_argument("--panel", action="store_true", help="log the panel's text at every move")
    p.add_argument("--dump-frames", action="store_true")
    p.add_argument("--lookahead", choices=["off", "boss", "elite", "all"], default="off")
    runs = p.add_mutually_exclusive_group()
    runs.add_argument("--combat-matrix", action="store_true", help="stage ten fights per run, switching all three lookahead modes")
    runs.add_argument("--full-run", action="store_true", help="play one run on screen through game over and capture the first boss search")
    p.add_argument("--device", default="auto")
    p.add_argument("--gpu-index", type=int, help="Godot rendering GPU when running multiple game copies")
    p.add_argument("--window", default="1600x900")
    p.add_argument("--x", type=int, default=60)
    args = p.parse_args()
    if args.full_run and (args.resume or "," in args.characters or args.mode == "both"):
        p.error("--full-run takes a single character and difficulty without --resume")
    work = args.work.resolve()
    game, out, data, coach_data = prepare(work, args)
    if args.install_only: return 0
    env = {**os.environ, "APPDATA": str(data), "STS2_COACH_DATA": str(coach_data), "STS2_COACH_TEST": str(out / "plan.json")}
    n = len(json.loads((out / "plan.json").read_text(encoding="utf-8"))["runs"])
    t = time.time()
    render = [] if args.gpu_index is None else ["--gpu-index", str(args.gpu_index)]
    proc = subprocess.Popen([str(game / "SlayTheSpire2.exe"), "--force-steam=off", *render], cwd=game, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        code = proc.wait(150 + n * (args.seconds + 30))
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        proc.kill()
        code = "killed after the time limit"
    print(f"the game ended after {time.time() - t:.0f} s: {code}; files in {out}")
    ok = report(out, coach_data)
    if args.combat_matrix:
        from combat_matrix import audit, summarize
        print("combat matrix", summarize(audit(out)))
    print("PASS" if ok and code == 0 else "FAIL")
    return 0 if ok and code == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
