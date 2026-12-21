"""One-time tool: writes server/student_config.json, the network and input settings of the student.

The student (code/spire_student.py of the training repository) has the six SpireNet v2.2 teachers' tokenizer settings and the union of their
feature modules. The run's checkpoint does not carry these settings, so they are taken from the teachers once and kept in this
repository; the coach itself needs no teacher weights. Depth and width come from the checkpoint, not from here.

    python scripts/export_student_config.py <folder with the six teacher .pt files>
"""
import json, sys
from pathlib import Path
import torch

CHARACTERS = "IRONCLAD SILENT DEFECT REGENT NECROBINDER FOOL".split()
OUT = Path(__file__).resolve().parent.parent / "server" / "student_config.json"


def main(folder):
    teachers = {}
    for c in CHARACTERS:
        path = next(Path(folder).glob(c + "-*.pt"))
        teachers[c] = torch.load(path, map_location="cpu", weights_only=True, mmap=True)
        print(c, path.name)
    first = teachers["IRONCLAD"]["extra"]
    tokenizer = dict(first["tokenizer"])
    for c, t in teachers.items():
        other = dict(t["extra"]["tokenizer"])
        assert other == tokenizer, (c, {k: (v, tokenizer.get(k)) for k, v in other.items() if v != tokenizer.get(k)})
    model = dict(first["model_config"])
    for t in teachers.values():   # as spire_student.parts(): every module any teacher has switched on
        model.update({k: v for k, v in t["extra"]["model_config"].items() if v is True})
    model.update(random_ban_input=False)
    for k in ("d_model", "n_layers", "n_heads", "d_ff"): model.pop(k)
    flags = {int(t["extra"].get("actor_reset_flags") or t["extra"].get("reset_flags") or 0) for t in teachers.values()}
    scales = {float(t["config"]["floors_scale"]) for t in teachers.values()}
    assert len(scales) == 1, scales
    print("teachers' reset flags:", flags)
    OUT.write_text(json.dumps(dict(
        tokenizer=tokenizer, model=model, floors_scale=scales.pop(),
        combat_temperature={c: float(t["config"]["combat_temperature"]) for c, t in teachers.items()}), indent=1) + "\n", encoding="utf-8")
    print("written", OUT)


if __name__ == "__main__": main(sys.argv[1])
