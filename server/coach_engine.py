"""The coach's inference: the student network on one public observation frame at a time.

The network, its inputs and its rules are the ones the PPO run plays with (code/spire_student.py, code/spire_v115.py,
code/ppo_actor.py of the training repository):
  - SpireNet with the union of the six v2.2 teachers' modules (student_config.json); depth and width are read from the
    checkpoint (36 layers, the final depth, since update 33080; 30 before);
  - the game's v0.115.0 vocabulary, catalog and card texts;
  - the EMA weights;
  - the repeated-state bans (CycleBan), fed with the player's own actions;
  - probabilities softmax(z / T), T the character's combat temperature in a fight and 1 elsewhere: the policy that is trained.
"""
from __future__ import annotations

import contextlib, json, logging, os, re, threading, time
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import torch

ROOT = Path(__file__).resolve().parent.parent
VOCAB = ROOT / "vocab"
# The network's tactical tables read the card texts from here when it is built: set before spire.model is imported.
os.environ["SPIREHOST_LOCALIZATION"] = str(VOCAB / "fair-localization-eng.json")

from spire.class_deck_mech import CD_FOOL_AIM_BURST, CD_FOOL_KI_STRETCH_TAROT
from spire.cycle import CycleBan
from spire.fool_mech import F_AIM_GEN, F_STRETCH_MULTI_BLK
from spire.model import BatchFastFlags, GraphRunner, ModelConfig, SpireNet
from spire.proto import Frame, parse_frame
from spire.removal import load_rule
from spire.schema import ActionCol, G, Kind, OptionCol, OptionFlag, SeatCol, Table, Verb
from spire.tokenize import BatchShape, Ent, Sample, Tokenizer, TokenizerConfig, batch_to, history_width
from spire.vocab import Catalog, Vocab
from search_worker import SearchWorker

log = logging.getLogger("coach")

# One CUDA graph, captured at start, for (nearly) every decision: the decision is padded to SHAPE and the graph replayed, about
# 30 ms instead of 350 ms on an RTX 5090 (36 layers), since the network is thousands of small operations and launching them is the slow part.
# FLAGS: the network's branches a one-player decision can need, without the Crystal Sphere's (which run without the graph).
SHAPE = BatchShape(1, 384, 128, 2048, 2048, 2048, 2048)
FLAGS = BatchFastFlags(has_multiseat=False, has_crystal=False, has_map_nodes=True, has_noncombat_macro=True)
SIZES = "tokens actions kids vars edges rows".split()
HEADS = ("logits", "value", "pwin_logit", "floors_pred", "hp_pred")
RESET_FLAGS = 134216475   # the observation format the student was trained on (calc6r4); the mod encodes its frames with it
SERVER = "coach/1"
POWERS = [f"{p}_POWER" for p in "COMPOST DISLIKE_YOU KI_VERSE SHOW_OFF SONG_PATH TUNE VIOLENT_CHORD YAH".split()]


def _melody(text: str) -> str:
    """v0.115.0 writes “Ki” [gold]Melody[/gold]; the text parsers know v0.114.0's [gold]Ki Melody[/gold] (spire_v115.melody)."""
    text = re.sub(r"“(\w+)” or “(\w+)” \[gold\]Melody\[/gold\]", r"[gold]\1 Melody[/gold] or [gold]\2 Melody[/gold]", text)
    return re.sub(r"“(\w+)” \[gold\]Melody\[/gold\]", r"[gold]\1 Melody[/gold]", text)


def _tokenizer_and_catalog(config: TokenizerConfig) -> tuple[Tokenizer, Catalog]:
    """The v0.115.0 vocabulary, and its catalog with the game's v0.115.0 card and power texts (spire_v115.tokenizer_and_catalog)."""
    vocab = Vocab.load(VOCAB / "vocab.json")
    raw = json.loads((VOCAB / "catalog.json").read_text(encoding="utf-8"))
    text = json.loads((VOCAB / "fair-localization-eng.json").read_text(encoding="utf-8"))["tables"]
    for k, levels in raw["categories"]["card"].items():
        new = text["cards"].get(vocab["card"].entries[int(k)] + ".description")
        if new is not None:
            for r in levels:
                if r.get("text"): r["text"] = _melody(new)
    for p in POWERS:
        raw["categories"]["power"][str(vocab["power"].index[p])]["text"] = _melody(text["powers"][p + ".smartDescription"])
    return Tokenizer(vocab, config), Catalog(raw, vocab)


@torch.no_grad()
def _v115_roles(net: SpireNet, vocab: Vocab) -> None:
    """The card roles the network's code lists by name, where v0.115.0 changed the card (spire_v115.apply)."""
    card = vocab["card"].index; fool, deck = net.fool_mech.fool_card_table, net.class_deck_mech.card_table
    for new, like, f, d in (("TUNE", "ARCHERY", F_AIM_GEN, CD_FOOL_AIM_BURST), ("HARMONIC_SHIELD", "CHO_FIRM", F_STRETCH_MULTI_BLK, CD_FOOL_KI_STRETCH_TAROT)):
        assert fool[card[like], f] == 1 and deck[card[like], d] == 1, like
        fool[card[new], f] = 1; deck[card[new], d] = 1


def load_student(path: Path, device: torch.device) -> tuple[SpireNet, Tokenizer, dict[str, Any], dict[str, Any]]:
    """(network with the EMA weights, tokenizer, student_config.json, the checkpoint's facts)."""
    config = json.loads((Path(__file__).with_name("student_config.json")).read_text(encoding="utf-8"))
    ck = torch.load(path, map_location="cpu", weights_only=True, mmap=True)
    state = ck["ema"]
    layers = 1 + max(int(k.split(".")[1]) for k in state if k.startswith("blocks."))
    ff, width = state["blocks.0.ff1.weight"].shape
    tok_config = dict(config["tokenizer"], removal_ratings=str(VOCAB / "removal-ratings.json"))
    tok_config["token_buckets"] = tuple(tok_config["token_buckets"])
    tok, catalog = _tokenizer_and_catalog(TokenizerConfig(**tok_config))
    net = SpireNet(tok.layout, ModelConfig(**config["model"], d_model=width, n_layers=layers, n_heads=8, d_ff=ff), catalog,
                   relic_mech_v2=False, fool_control_v2=False, calc6r5_fixes=False)
    _v115_roles(net, catalog.vocab)
    net.load_state_dict(state, strict=True)
    meta = dict(ck.get("meta") or {}, updates=int(ck["counters"]["updates"]), layers=layers, width=width, params=sum(p.numel() for p in net.parameters()))
    return net.to(device).eval().requires_grad_(False), tok, config, meta


NO_MOVE = -2     # `prev_action` of Coach.infer
CARD_PACK = 3   # OptionCol.KEY_ID of a card reward on the reward screen


def packs(f: Frame) -> list[int]:
    """The action rows that open a card reward, in screen order."""
    a, o = f.table(Table.ACTIONS), f.table(Table.OPTIONS)
    return [i for i in range(f.n_actions) if a[i, ActionCol.VERB] == Verb.CHOOSE_OPTION and o[a[i, ActionCol.SRC_ROW], OptionCol.KEY_ID] == CARD_PACK]


class SkippedPacks:
    """The card rewards of the current reward screen that the player has opened and left without a card. The game lets them be
    opened again; the engine of the training does not, so the AI has never learned when that is worth it."""
    def __init__(self) -> None:
        self.room, self.count, self.opened, self.skipped = None, 0, None, set()

    def chose(self, f: Frame, action: int) -> None:
        """The player's action at decision `f`."""
        if f.gvals[G.KIND] == Kind.REWARD:
            rows = packs(f); self.opened = rows.index(action) if action in rows else None

    def rows(self, f: Frame) -> list[int]:
        """The rows of the skipped card rewards at decision `f`, the game's next one."""
        g = f.gvals; room = (int(g[G.ACT_INDEX]), int(g[G.TOTAL_FLOOR]), int(g[G.ROOM_TYPE]))
        if room != self.room: self.room, self.count, self.opened, self.skipped = room, 0, None, set()
        if g[G.KIND] == Kind.CARD_REWARD and self.opened is None and self.count == 1: self.opened = 0   # (opened by an action the mod missed)
        if g[G.KIND] != Kind.REWARD: return []
        rows = packs(f)
        if self.opened is not None:
            if len(rows) == self.count: self.skipped.add(self.opened)
            else: self.skipped = {k - (k > self.opened) for k in self.skipped if k != self.opened}
        self.count, self.opened = len(rows), None
        return [rows[k] for k in sorted(self.skipped) if k < len(rows)]


def asked(f: Frame) -> np.ndarray:
    """The rows the student was trained to choose between. The mod's list has moves the engine of the training never offers (they are
    masked in its loss, so the network's number for them means nothing): throwing a potion away, except to make room for one on the
    reward screen or in the shop."""
    keep = np.ones(f.n_actions, bool)
    a, o = f.table(Table.ACTIONS), f.table(Table.OPTIONS)
    discards = a[:f.n_actions, ActionCol.VERB] == Verb.DISCARD_POTION
    full = discards.sum() >= f.table(Table.SEATS)[max(int(f.gvals[G.ACTING_SEAT]), 0), SeatCol.POTION_SLOTS]
    offers = o[o[:, OptionCol.REF_TABLE] == Table.POTIONS, OptionCol.FLAGS]
    buy = OptionFlag.STOCKED | OptionFlag.AFFORDABLE
    kind = int(f.gvals[G.KIND])
    if not (full and (kind == Kind.REWARD and len(offers) or kind == Kind.SHOP and ((offers & buy) == buy).any())): keep[discards] = False
    return keep


class Game:
    """What the coach remembers of one run: the repeated-state bans, the skipped card rewards and the last decision, until the
    player's action is known."""
    def __init__(self, cycle: CycleBan) -> None:
        self.cycle, self.packs, self.pending, self.key, self.reply = cycle, SkippedPacks(), None, None, None


class Coach:
    def __init__(self, checkpoint: str | Path, device: str = "auto") -> None:
        if device == "auto": device = "cuda:0" if torch.cuda.is_available() else "cpu"
        self.device, self.path, self.lock = torch.device(device), Path(checkpoint), threading.Lock()
        t = time.perf_counter()
        self.net, self.tok, self.config, self.meta = load_student(self.path, self.device)
        self.vocab, self.temperature = self.tok.vocab, self.config["combat_temperature"]
        self.removal = load_rule(self.vocab, VOCAB / "removal-ratings.json")
        self.games: dict[str, Game] = {}
        self.search = SearchWorker(ROOT)
        with self.on_device():
            self.graph = GraphRunner(self.net, self.tok) if self.device.type == "cuda" else None
            self.warm_up()
        log.info("loaded %s: update %d, %d layers, %.0fM parameters, on %s in %.1f s", self.path.name, self.meta["updates"],
                 self.meta["layers"], self.meta["params"] / 1e6, self.device, time.perf_counter() - t)

    # ---- requests -------------------------------------------------------------------------------------------------------

    def hello(self) -> dict[str, Any]:
        return dict(ok=True, server=SERVER, reset_flags=RESET_FLAGS, vocab_hash=int(self.vocab.hash), device=str(self.device),
                    model=self.path.stem, updates=self.meta["updates"], layers=self.meta["layers"], saved=str(self.meta.get("saved", "")))

    def handle(self, header: Mapping[str, Any], frame: bytes) -> dict[str, Any]:
        op = header.get("op")
        if op == "hello": return self.hello()
        if op == "infer":
            with self.lock, self.on_device():
                game = str(header["game"])
                answer = self.infer(game, frame, int(header.get("prev_action", -1)), header.get("prev_step_id"), bool(header.get("peek", False)))
                if header.get("search") is not None and "search" not in answer:
                    answer["search"] = self.search.run(header["search"], header["groups"], answer, self.evaluate_leaf)
                if "search" in answer and header.get("search") is None:
                    return {k: v for k, v in answer.items() if k != "search"}
                return answer
        if op == "reset":
            with self.lock: return dict(ok=True, cleared=self.games.pop(str(header["game"]), None) is not None)
        raise ValueError(f"unknown op {op!r}")

    def infer(self, game: str, data: bytes, prev_action: int = -1, prev_step: int | None = None, peek: bool = False) -> dict[str, Any]:
        """The AI's opinion on a decision. `prev_action`: the player's action row at the game's previous decision (step
        `prev_step`), -1 when unknown, NO_MOVE when there was none (the map was closed again, or the screen has changed by itself). `peek`: a look that is not the player's next decision (an open map): nothing is remembered."""
        f = parse_frame(data)
        if not f.is_obs or f.n_actions <= 0: raise ValueError("not a decision frame")
        if f.vocab_hash != self.vocab.hash: raise ValueError(f"the mod's vocabulary {f.vocab_hash} is not the model's {self.vocab.hash}: rebuild the mod")
        g = self.games.get(game)
        if g is None:
            while len(self.games) >= 8: self.games.pop(next(iter(self.games)))
            g = self.games[game] = Game(self.trackers())
        key = (f.episode_id, f.step_id)
        if g.key == key and g.reply is not None: return g.reply   # (the player is back from a look at the map, or changed the language)
        forgot = False
        if not peek and g.pending is not None:
            p, first = g.pending, g.reply["actions"][0]["row"]; g.pending = None
            known = 0 <= prev_action < p.n_actions and (prev_step is None or int(prev_step) == int(p.step_id))
            if known and prev_action not in g.cycle.active_bans:
                g.cycle.record(p, prev_action)
                if prev_action != first: g.cycle.path.clear(); g.cycle.positions.clear()
            elif known: g.cycle.clear()   # (a move the AI rules out)
            elif prev_action == NO_MOVE:
                g.cycle.observed = None; g.cycle.path.clear(); g.cycle.positions.clear()
            else: g.cycle.clear(); forgot = not p.gvals[G.IN_COMBAT]   # (nothing is remembered from move to move of a fight)
            # The bans keep the AI from going round in circles. A round with a step of the player's own (another move than the AI's first
            # choice, a look at the map) is none: without the path the same screen gets the same advice again.
            if known: g.packs.chose(p, prev_action)
        t = time.perf_counter()
        enc = self.tok.encode_batch([f], sort=False)
        cycle, seen = (self.trackers(), SkippedPacks()) if peek else (g.cycle, g.packs)   # (both count within a room; an open map is outside)
        try:
            skipped = seen.rows(f)
            cycle.observe(f, enc.samples()[0], extra_bans=skipped)
            if set(np.flatnonzero(asked(f))) <= set(cycle.active_bans):   # (nothing is left to recommend)
                cycle.clear(); cycle.observe(f, enc.samples()[0], extra_bans=skipped)
            out = self.forward(enc, int(f.gvals[G.KIND]) == Kind.CRYSTAL)
        except Exception:
            if not peek: g.cycle.clear(); g.pending = None
            raise
        reply = self.reply(f, out, cycle.active_bans)
        reply.update(ms=(time.perf_counter() - t) * 1e3, forgot=forgot, updates=self.meta["updates"])
        if not peek: g.pending, g.key, g.reply = f, key, reply
        return reply

    # ---- the model ------------------------------------------------------------------------------------------------------

    def evaluate_leaf(self, data: bytes) -> dict[str, Any]:
        """Hypothetical choices must never advance the player's bans, packs or last decision."""
        f = parse_frame(data)
        if not f.is_obs or f.vocab_hash != self.vocab.hash:
            raise ValueError("incompatible search frame")
        enc = self.tok.encode_batch([f], sort=False)
        cycle = self.trackers()
        cycle.observe(f, enc.samples()[0])
        return self.reply(f, self.forward(enc, int(f.gvals[G.KIND]) == Kind.CRYSTAL), cycle.active_bans)

    def trackers(self) -> CycleBan:
        c = self.tok.config
        assert c.cycle_ban and not c.public_history
        return CycleBan(self.vocab, commit_select=c.commit_select, removal=self.removal, mode=c.rules_mode,
                        mask_dominated_potion_discard=c.mask_dominated_potion_discard, mask_reward_relic_before_card=c.mask_reward_relic_before_card)

    def on_device(self):
        """The model's GPU as the calling thread's current one: graphs are captured and replayed on the current GPU's stream."""
        return torch.cuda.device(self.device) if self.device.type == "cuda" else contextlib.nullcontext()

    def warm_up(self) -> None:
        """A first forward on an empty decision: compiles the kernels and captures the graph before the player's first decision."""
        w = self.tok.width
        empty = Sample(np.array([Ent.GLOBAL, Ent.DECISION, Ent.ACTION], np.int8), np.zeros((3, w), np.int16), np.full((3, 3), -1, np.int16),
                       np.zeros((0, 3), np.int16), np.array([0, 1, 2, 0, 0, 0], np.int16), (2, 0, 0, 1), np.zeros(history_width(w), np.int16))
        if self.graph is not None: self.graph.run(self.tok.collate([empty], shape=SHAPE), SHAPE, 1, flags=FLAGS)
        else: self.eager(self.tok.collate([empty]))

    def eager(self, batch) -> dict[str, np.ndarray]:
        with torch.inference_mode(), torch.autocast(self.device.type, dtype=torch.bfloat16, enabled=self.device.type == "cuda"):
            out = self.net(batch_to(batch, self.device))
        return {k: out[k][0].float().cpu().numpy() for k in HEADS}

    def forward(self, enc, crystal: bool = False) -> dict[str, np.ndarray]:
        natural = self.tok.shape_encoded(enc, 0, 1)
        if self.graph is None or crystal or any(getattr(natural, k) > getattr(SHAPE, k) for k in SIZES):
            return self.eager(self.tok.collate_encoded(enc, 0, 1))
        out = self.graph.run(self.tok.collate_encoded(enc, 0, 1, shape=SHAPE), SHAPE, 1, clone=False, flags=FLAGS)
        return {k: out[k][0].float().cpu().numpy() for k in HEADS}

    def character(self, f: Frame) -> str:
        seats = f.table(Table.SEATS)
        return self.vocab["character"].entries[int(seats[max(int(f.gvals[G.ACTING_SEAT]), 0), SeatCol.CHARACTER_ID])]

    def reply(self, f: Frame, out: dict[str, np.ndarray], banned) -> dict[str, Any]:
        n = f.n_actions; z = out["logits"][:n].astype(np.float64)
        legal = np.isfinite(z); assert set(np.flatnonzero(~legal)) == set(banned), "the network's mask is not the tracker's"
        ranked = legal & asked(f)
        if not ranked.any(): ranked = legal
        fight = bool(f.gvals[G.IN_COMBAT]) and int(f.gvals[G.KIND]) in (Kind.COMBAT, Kind.CARD_SELECT)
        who = self.character(f)
        q = np.zeros(n)
        if ranked.any():
            y = z[ranked] / (self.temperature.get(who, 1.) if fight else 1.); y = np.exp(y - y.max()); q[ranked] = y / y.sum()
        order = sorted(range(n), key=lambda i: (not ranked[i], -q[i], i))
        return dict(ok=True, pwin=float(1 / (1 + np.exp(-float(out["pwin_logit"])))), value=float(out["value"]),
                    floors=float(out["floors_pred"]) * self.config["floors_scale"], hp=float(out["hp_pred"]) if f.gvals[G.IN_COMBAT] else None,
                    character=who, actions=[dict(row=i, prob=float(q[i]), out=not bool(ranked[i])) for i in order])
