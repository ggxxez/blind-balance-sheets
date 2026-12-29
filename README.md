# Reading the numbers, or remembering the name?

I gave Claude Opus 5.6 the financial statements of 80 stressed US companies and asked which would go bankrupt. With the
names hidden it scored an AUC of 0.98. It had also recognised 56 of the 80 companies from their ratios, so that score cannot
show whether it reads statements or remembers outcomes.

This matters to anyone who tests an AI model on past companies before trusting it with new ones.

![Same figures under two names](docs/example.png)

## What I found

| Question | Answer |
|---|---|
| Does scaling the amounts hide a company? | No. With exact ratios Claude named 56 of 80, and every name it offered was right. |
| Does a 15% random error on every figure hide it? | Not fully. It still named 11 of 80. |
| With blurred figures, does it beat the Altman Z'' formula? | Not shown. AUC 0.90 against 0.79, but it recognised more companies than the limit of 8 set in advance. Without those companies the lead is 0.07 (95% interval -0.01 to 0.18). |
| Does the name move the answer when the figures stay the same? | Yes, by 18 points on average (95% interval 15 to 21). Changing the figures moves it by 22 (17 to 27). Which is stronger is undecided. |
| Does "use nothing that became known later" remove the memory? | It lowers the average for failed companies from 97% to 45%. The ranking stays almost perfect (AUC 1.000 without the sentence, 0.989 with it). |

AUC is the chance that a failed company is ranked as riskier than a survivor: 0.5 is a coin flip, 1.0 is perfect. The first
row and the 0.98 use all 80 companies. Everything else uses 35 matched pairs, after five wrong labels were removed.

The clearest example uses one set of figures, J.Jill's, under two names. Labelled J.Jill it got 11%: "the losses reflect the
pandemic ... and stores were recovering." Labelled Sequential Brands, which went bankrupt, it got 45%: "leaves almost no
liquidity." This is one of the largest swings, not a typical one.

## What was already known

The main effect is not new. Three papers matter most:

- [Fang, Hu, Tang, Wallis and Yang (2026)](https://ssrn.com/abstract=7429342) studied 443 US bankruptcies using the text of annual
  reports. Naming the company raised the default probability by 20 points for firms that failed, and removing identities cut
  AUC from 0.97 to 0.84.
- [Jiang, Johnson and O'Cofaigh (2026)](https://arxiv.org/abs/2612.05014) found that four leading models name 82-87% of public firms
  from anonymised statements and an industry.
- [Lopez-Lira, Tang and Zhu (2025)](https://arxiv.org/abs/2504.14765) showed that telling a model to respect a cut-off date does not
  prevent recall, and that masking often fails.

This is a small case study in the same line. It adds three details I did not find elsewhere in a limited search: how
recognition falls when figures are scaled and then blurred, what happens when names are swapped on identical figures, and that
the instruction changes the probabilities while leaving the ranking in place.

## How it was done

1. **Rules first.** [RULES.md](RULES.md) was committed before any company was drawn.
2. **Companies.** 40 filed an 8-K reporting a bankruptcy within 30 to 540 days of an annual report. Each was matched with a survivor of
   similar size, industry and date that also looked stressed. Figures are those available on the filing day.
3. **Sealed key.** The fingerprint of the answer key was committed before judging, and the key was opened after the round 1
   answers were committed.
4. **Round 2.** When round 1 turned out to be leaking, [new rules](RULES-2.md) were written, reviewed and committed before any
   new answer. Each figure got its own random error, and names were swapped within pairs.
5. **Isolated judges.** Every session read one file of ten companies and used no other tool. All 56 session logs were checked.

## What went wrong along the way

- Five "failed" companies had not filed for Chapter 11 themselves. For four, such as NRG Energy, only a relative did. Aralez
  filed in Canada. They were found after round 1 was scored, and dropping them raises Claude's round 1 AUC from 0.981 to 0.996.
- The first draft of round 2 gave the swap away in its file names. A review caught it before use.
- The draw crashed once and was restarted, and one launch of the judges was stopped and repeated. Both are in the rules files.

## Limits

- Part of the name effect is fair: an analyst on the day would also know the company. This test cannot separate that from
  memory of what happened next.
- Recognising a company does not prove that memory drove the answer.
- One model decided the tests, with one run per prompt and ten companies per session.
- Half the companies here failed. In real life one or two in a hundred do.
- The labels were checked by AI agents against linked sources, not by hand.
- I built this with Claude, the same family of model that was tested.

## Run it

```
uv sync
uv run pytest
PYTHONPATH=src uv run python -m blind.score          # round 1, checks the fingerprint
PYTHONPATH=src uv run python -m blind.round2 score   # round 2
PYTHONPATH=src uv run python -m blind.page           # rebuilds docs/index.html
```

The answers are in `results/`, so scoring needs no model. Company data comes from SEC EDGAR. This is a study of an AI model,
not advice about any company. Code is under the MIT licence.
