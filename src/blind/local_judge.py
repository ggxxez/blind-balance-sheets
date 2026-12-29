"""Second judge: an open model run locally through Ollama, repeatable by anyone."""

import json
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
        "options": {"temperature": 0, "seed": 617, "num_ctx": 32768},
    }
    request = urllib.request.Request(
        "http://localhost:11434/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=1800) as response:
        return json.loads(json.loads(response.read())["message"]["content"])["answers"]


def main() -> None:
    answers: dict[str, list] = {}
    for condition in ("blind", "named", "name_only"):
        folder = sec.ROOT / ("results" if condition == "blind" else "sealed") / "prompts"
        answers[condition] = []
        for path in sorted(folder.glob(f"{condition}_*.txt"), key=lambda p: int(p.stem.split("_")[-1])):
            prompt = path.read_text(encoding="utf-8")
            batch = ask(prompt, condition == "blind")
            print(condition, path.stem, len(batch), flush=True)
            answers[condition] += batch
    target = sec.ROOT / "sealed" / "judgments_gpt-oss-20b.json"
    target.write_text(json.dumps(answers, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
