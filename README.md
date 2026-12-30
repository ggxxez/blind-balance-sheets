# Reading the numbers, or remembering the name?

I gave Claude Opus 5.6 the financial statements of 80 stressed US companies and asked how likely each was to file for Chapter 11
within 540 days of its annual report. With the names hidden it scored an AUC of 0.98. It had also recognised 56 of the 80
companies from their ratios, so that score cannot show whether it reads statements or remembers outcomes.

This matters to anyone who tests an AI model on past companies before trusting it with new ones.

![Same figures with and without a name](docs/example.png)

## What I found

AUC is the chance that a company that filed is ranked as riskier than one that did not: 0.5 is a coin flip, 1.0 is perfect.

**Round 1, all 80 companies**

| Question | Answer |
|---|---|
| Does multiplying all of a company's amounts by one secret number hide it? | No. The ratios stay exact, and Claude named 56 of 80. Every name it offered was right. |
| Test 1, set in advance: with names hidden, does Claude beat the Altman Z'' formula? | Formally yes: 0.98 against 0.78, a lead of 0.21 (95% interval 0.11 to 0.32). I do not count it as skill, because of the 56 names. |
| Test 2, set in advance: does showing the name raise the score? | Not shown: -0.004 (-0.024 to 0.015). The hidden-name score was already near the ceiling. |
| What does a model that recognises nobody score? | gpt-oss:20b, a small open model run locally, named none correctly and scored 0.73. It is also a much weaker model, so this does not isolate memory. |

**Round 2, 35 pairs left after wrong labels were removed (name counts use all 80 companies)**

| Question | Answer |
|---|---|
| Does blurring every figure by about 15% hide the companies? | Not fully. Claude still named 11 of 80, above the limit of 8 set in advance. |
| Test 3: with blurred figures, does Claude beat the formula? | Not decided, because of the 11 names. AUC is 0.90 against 0.79 for Altman and 0.77 for liabilities over assets. The lead over Altman is 0.10 (0.03 to 0.19), or 0.07 (-0.01 to 0.18) without the companies it named. |
| Test 4: does the name move the answer when the figures stay the same? | Yes. Swapping the name moves the probability by 18 points on average (15 to 21). Changing the figures moves it by 22 (17 to 27). Which is stronger is undecided. |
| Is a model that recognises nobody pulled by the name too? | Not shown. gpt-oss:20b named none correctly. Swapping the name moved it by 3 points (-1 to 7), changing the figures by 27 (17 to 37). Its AUC on blurred figures was 0.85, not shown to beat the formula (lead 0.06, -0.03 to 0.16). This is description, not one of the tests. |
| Does telling the model to use nothing that became known later remove the memory? | Not from the ranking. With real names and exact figures, the average for companies that filed falls from 96% to 45%, but AUC barely moves: 1.000 without the instruction, 0.989 with it. |

The picture above uses one set of figures, J.Jill's, which did not go bankrupt. With its own name it got 11%. With no name, or with
the name of Sequential Brands, which did go bankrupt, it got 45%. The reasons changed too. This is one of the largest swings, not a
typical one.

Two details point in opposite directions. In 13 of its hidden-name answers Claude said outright that it recalled the filing. But
among the 24 companies it did not name it still scored 0.96. Only 6 of those had filed, and the formula also does better on them
(0.86), so that is a hint of skill and no more.

## Now running: a forecast that cannot be remembered

Everything above happened before the model was trained. So on 30 December 2026 I locked forecasts for 2027, which no model can have seen.

- **575 living US companies**, every one that met [fixed rules](RULES-3.md) for size and financial stress.
- **The question:** how likely is each to file for Chapter 7 or 11 during 2027? Claude Opus 5.6 and gpt-oss:20b answered twice, once with
  the name and exact figures, once with blurred figures and no name.
- **The opponents:** Altman Z'' and liabilities over assets.

| Expected filings in 2027 | With name | Without name |
|---|---|---|
| Claude Opus 5.6 | 12.2 | 15.5 |
| gpt-oss:20b | 192.2 | 228.5 |

Claude named 151 of the 575 companies from the blurred figures, so the second test is also scored without them.

The names and single forecasts are sealed, because these companies are alive. Published now are the [fingerprint](results/forward_seal.json)
of the sealed file and its [OpenTimestamps proof](results/forward_seal.json.ots). Scoring starts on 31 January 2028 at the earliest, needs
at least 10 filings, and will be published whatever it shows. Until then there is no result.

## What was already known

The main effect is not new. Three papers matter most:

- [Fang, Hu, Tang, Wallis and Yang (2026)](https://ssrn.com/abstract=7429342) studied 443 US bankruptcies using the Risk Factors
  section of annual reports. Naming the company raised the default probability by 20 points for firms that failed and lowered it by 7
  for survivors. Removing identities cut AUC from 0.97 to 0.84.
- [Jiang, Johnson and O'Cofaigh (2026)](https://arxiv.org/abs/2612.05014) found that four leading models name 82-87% of public firms
  from anonymised statements and an industry.
- [Lopez-Lira, Tang and Zhu (2025)](https://arxiv.org/abs/2504.14765) showed that telling a model to respect a cut-off date does not
  prevent recall, and that masking often fails.

This is a small case study in the same line. It adds three details I did not find elsewhere in a limited search: how often companies
are still recognised when figures are scaled or blurred, what happens when names are swapped on identical figures, and that the
instruction changes the probabilities while leaving the ranking in place.

## How it was done

1. **Rules first.** [RULES.md](RULES.md) was committed before any company was drawn. Later amendments are listed at its end; none changed
   the tests.
2. **Companies.** 40 reported a bankruptcy to the SEC between 30 and 540 days after an annual report. Each was matched with a
   survivor of similar size, industry and date that showed at least one sign of stress: a net loss, current liabilities above current
   assets, or operating income below interest expense. Figures are those available on the filing day.
3. **Sealed key.** The fingerprint of the answer key was committed before judging. The key was opened after the round 1 answers were
   committed.
4. **Round 2.** When round 1 turned out to be leaking, [new rules](RULES-2.md) were written, reviewed and committed before any new answer.
   Each figure got its own random error, and names, with their fiscal year-end, were swapped within pairs.
5. **Isolated judges.** Every session read one file of ten companies and used no other tool. I checked all 56 Claude session logs for
   this. The logs are not published.

## What went wrong along the way

- Five "failed" companies had not filed for Chapter 11 themselves. NRG Energy, Clear Channel Outdoor, UpHealth and Ascent Capital
  reported the bankruptcy of a parent or subsidiary, and Aralez filed in Canada. This was found after round 1 was scored. Dropping
  them raises Claude's round 1 AUC from 0.981 to 0.996.
- The round 1 prompt with hidden names lacked the instruction to ignore later knowledge, which the other prompts had. So test 2 changed
  two things at once, and the fall from 56 to 11 names cannot be credited to the blurring alone.
- The first draft of round 2 gave the swap away in its file names. A review caught it before use.
- The draw crashed once and was restarted, and one launch of the judges was stopped and repeated.

## Limits

- Every outcome in rounds 1 and 2 happened before the model was trained. Round 3 is there to fix this.
- Part of the name effect is fair: an analyst on the day would also know the company.
- Recognising a company does not prove that memory drove the answer.
- Claude alone decides the tests, with one run per prompt and ten companies per session. The two models differ in much more than
  what they remember, so the contrast between them is a clue, not proof.
- Half the companies here failed. In real life one or two in a hundred do.
- The labels were checked by AI agents against linked sources, not by hand.
- Total liabilities is computed as assets minus equity, so for a few companies it includes preferred stock.
- I built this with Claude, the same family of model that was tested.

## Run it

```
uv sync
uv run pytest
PYTHONPATH=src uv run python -m blind.score          # round 1, checks the fingerprint
PYTHONPATH=src uv run python -m blind.round2 score   # round 2
PYTHONPATH=src uv run python -m blind.page           # rebuilds docs/index.html
```

The answers of rounds 1 and 2 are in `results/`, so scoring them needs no model. Round 3 needs the sealed file. Company data comes from SEC EDGAR. This is a study of an AI model, not
advice about any company. Code is under the MIT licence.
