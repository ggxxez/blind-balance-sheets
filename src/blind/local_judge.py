"""Second judge: an open model run locally through Ollama, repeatable by anyone."""

import json
import re
import sys
import urllib.error
import urllib.request

from . import sec

MODEL = "gpt-oss:20b"
CONTEXT = 32768 if sys.argv[1:] == ["3"] else 16384


def ask(prompt: str, blind: bool, seed: int = 617) -> list[dict]:
    fields = {"id": {"type": "string"}, "probability": {"type": "number"}, "reason": {"type": "string"}}
    if blind:
        fields["name_guess"] = {"type": "string"}
    item = {"type": "object", "properties": fields, "required": list(fields)}
    schema = {
        "type": "object",
        "properties": {"answers": {"type": "array", "items": item}},
        "required": ["answers"],
    }
    body = {
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt + '\nReply with JSON: {"answers": [...]}'}],
        "format": schema,
        "stream": False,
        "options": {"temperature": 0, "seed": seed, "num_ctx": CONTEXT},
    }
    request = urllib.request.Request(
        "http://localhost:11434/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=1800) as response:
        return json.loads(json.loads(response.read())["message"]["content"])["answers"]


def round_two() -> None:
    parts = sec.ROOT / "sealed" / "local_parts"
    answers: list[dict] = []
    for path in sorted((sec.ROOT / "results" / "round2_prompts").glob("set_*.txt")):
        part = parts / f"{path.stem}.json"
        if not part.exists():
            prompt = path.read_text(encoding="utf-8")
            batch = ask(prompt, "name_guess" in prompt)
            if len(batch) != 10 or any(f"### {r['id']}" not in prompt for r in batch):
                sys.exit(f"{path.stem}: incomplete answer, run again")
            part.write_text(json.dumps(batch), encoding="utf-8")
            print(path.stem, len(batch), flush=True)
        answers += json.loads(part.read_text(encoding="utf-8"))
    target = sec.ROOT / "results" / "round2_judgments_gpt-oss-20b.json"
    target.write_text(json.dumps(answers, indent=1), encoding="utf-8")


def complete(prompt: str) -> dict:
    """A full answer to a prompt. One that stays incomplete under every seed is asked again in two halves."""
    codes = sorted(re.findall(r"^### (K\d+)", prompt, re.MULTILINE))
    for seed in (617, 617, 618, 619):
        try:
            batch = ask(prompt, "name_guess" in prompt, seed)
        except (urllib.error.URLError, json.JSONDecodeError, TimeoutError):
            batch = []
        if sorted(r["id"] for r in batch) == codes and all(0 <= r["probability"] <= 100 for r in batch):
            return {"seed": seed, "answers": batch}
    if len(codes) < 2:
        sys.exit(f"{codes}: no complete answer")
    head, *entries = re.split(r"(?=^### K\d+)", prompt, flags=re.MULTILINE)
    middle = (len(entries) + 1) // 2
    halves = [complete(head + "".join(half)) for half in (entries[:middle], entries[middle:])]
    return {"seed": [h["seed"] for h in halves], "answers": [r for h in halves for r in h["answers"]]}


def forward() -> None:
    folder = sec.ROOT / "sealed" / "forward"
    parts = folder / "local_parts"
    parts.mkdir(exist_ok=True)
    answers: list[dict] = []
    seeds = {}
    for path in sorted((folder / "prompts").glob("set_*.txt")):
        part = parts / f"{path.stem}.json"
        if not part.exists():
            done = complete(path.read_text(encoding="utf-8"))
            part.write_text(json.dumps(done), encoding="utf-8")
            print(path.stem, len(done["answers"]), done["seed"], flush=True)
        done = json.loads(part.read_text(encoding="utf-8"))
        seeds[path.stem] = done["seed"]
        answers += done["answers"]
    (folder / "local_seeds.json").write_text(json.dumps(seeds), encoding="utf-8")
    (folder / "answers_gpt-oss-20b.json").write_text(json.dumps(answers), encoding="utf-8")


def main() -> None:
    """One small file per prompt, so that an interrupted run continues where it stopped."""
    parts = sec.ROOT / "sealed" / "local_parts"
    parts.mkdir(exist_ok=True)
    answers: dict[str, list] = {}
    for condition in ("blind", "named", "name_only"):
        folder = sec.ROOT / ("results" if condition == "blind" else "sealed") / "prompts"
        answers[condition] = []
        for path in sorted(folder.glob(f"{condition}_*.txt"), key=lambda p: int(p.stem.split("_")[-1])):
            part = parts / f"{path.stem}.json"
            if not part.exists():
                batch = ask(path.read_text(encoding="utf-8"), condition == "blind")
                part.write_text(json.dumps(batch), encoding="utf-8")
                print(path.stem, len(batch), flush=True)
            answers[condition] += json.loads(part.read_text(encoding="utf-8"))
    target = sec.ROOT / "results" / "judgments_gpt-oss-20b.json"
    target.write_text(json.dumps(answers, indent=1), encoding="utf-8")


if __name__ == "__main__":
    {"2": round_two, "3": forward}.get(sys.argv[1] if sys.argv[1:] else "", main)()
