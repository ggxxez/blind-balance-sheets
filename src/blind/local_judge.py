"""Second judge: an open model run locally through Ollama, repeatable by anyone."""

import json
import sys
import urllib.request

from . import sec

MODEL = "gpt-oss:20b"


def ask(prompt: str, blind: bool) -> list[dict]:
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
        "options": {"temperature": 0, "seed": 617, "num_ctx": 16384},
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
    round_two() if sys.argv[1:] == ["2"] else main()
