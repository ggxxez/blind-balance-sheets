import re

import pytest

from blind import local_judge

PROMPT = "Instructions.\n\n" + "".join(f"### K{n}\nfigures {n}\n\n" for n in range(1000, 1005))


def answers(prompt, skip=()):
    codes = re.findall(r"^### (K\d+)", prompt, re.MULTILINE)
    return [{"id": c, "probability": 1, "reason": ""} for c in codes if c not in skip]


def test_incomplete_file_is_asked_again_in_halves(monkeypatch):
    asked = []

    def ask(prompt, blind, seed):
        asked.append(prompt)
        return answers(prompt, skip=("K1003",) if prompt == PROMPT else ())

    monkeypatch.setattr(local_judge, "ask", ask)
    done = local_judge.complete(PROMPT)
    assert [r["id"] for r in done["answers"]] == [f"K{n}" for n in range(1000, 1005)]
    assert done["seed"] == [617, 617]
    assert len(asked) == 6 and all(p.startswith("Instructions.") for p in asked)


def test_complete_file_is_asked_once(monkeypatch):
    monkeypatch.setattr(local_judge, "ask", lambda prompt, blind, seed: answers(prompt))
    assert local_judge.complete(PROMPT)["seed"] == 617


def test_a_company_that_is_never_answered_stops_the_run(monkeypatch):
    monkeypatch.setattr(local_judge, "ask", lambda prompt, blind, seed: answers(prompt, skip=("K1003",)))
    with pytest.raises(SystemExit):
        local_judge.complete(PROMPT)
