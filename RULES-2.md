# Round 2 rules, written after round 1 was scored and before any round 2 judgment

## Why there is a round 2
In round 1 the model named 56 of 80 "anonymous" companies. One hidden factor per company left every ratio exact, and the
ratios gave the companies away. So its score cannot tell reading from remembering. Round 2 hides the companies better and
measures the pull of the name against the pull of the figures.

A first draft of these rules was reviewed before use and changed: its file names gave the swap away, and its swapped
figures kept the exact ratios the model had already recognised.

The outcomes are public now, so round 2 depends on judges seeing only their own file. Files have neutral names (set_01 to
set_32, conditions mixed, fresh ids, never both members of a pair in one file). Logs are checked as in round 1. Judges do
see the name of the working folder, "blind-balance-sheets", the same in every condition.

## Labels
Round 1 counted an 8-K with Item 1.03 as failure, but that form is also used when only a relative of the company goes
bankrupt. All 80 labels were checked against sources (results/label_check.json). Five "failed" companies did not
themselves file for Chapter 11: Ascent Capital, NRG Energy, Clear Channel Outdoor, UpHealth (only relatives filed) and Aralez
(filed in Canada). Their pairs are dropped from round 2 decisions, leaving 35 pairs. Round 1 is shown both ways. This check followed
the scoring of round 1, and dropping these pairs raises the model's round 1 score.

## Figures
Every figure is multiplied by its own random error (log-normal, sd 15%), then shown as a share of report-year total
assets (100) with two significant digits. One draw of the errors is used in conditions 4, 5 and 6. No amounts are shown.

## Conditions
4. **blurred**: figures and industry, no name. The model is asked to guess the name.
5. **own name**: the same blurred figures with the company's real name and fiscal year.
6. **swapped name**: the same blurred figures with the name and fiscal year of the other company in the pair.
7. **no instruction**: round 1's "named" prompt with exact figures, without the sentence telling the model to use nothing
   that became known later. Compared with round 1 this isolates that sentence. Description only.

Conditions 4 to 6 carry the sentence. The model is not told that names may be wrong.

## Tests
- **Hiding check**: at most 8 of 80 names guessed. If more, test 3 is reported as contaminated.
- **Test 3**: does Claude on blurred figures beat Altman Z'' on the same blurred figures? Yes only if the 95% interval of the
  difference in AUC is above zero, both on all 35 pairs and after dropping every pair with a correctly named company.
- **Test 4**: does the name move the answer? Conditions 5 and 6 give four answers per pair: failed or surviving
  figures, under a failed or surviving name.
  Name effect = average rise in probability when the name changes from survivor to failed, figures fixed.
  Figure effect = average rise when the figures change from survivor to failed, name fixed.
  The name matters if the 95% interval of the name effect is above zero. The stronger one is whichever is larger, if the
  interval of the difference excludes zero.

## Judges and scoring
Claude Opus 5.6 at high effort decides the tests, ten companies per session. gpt-oss:20b is description. Bootstrap over
pairs, 10,000 draws. Liabilities over assets is shown next to Altman. Nothing from round 1 is replaced.

## Known limits
- Altman uses one year and four ratios, and survivors were screened for stress in ways that overlap with it. Beating it
  means beating a simple formula on a hard sample, not matching an analyst.
- Swapped tables can look odd for the company named. Pairs share an industry group, not a business.
- For a few companies the only long-term debt tag includes the part due within a year, so that part appears twice.
- Round 1 matched balance sheet dates within 46 days, which can cross a quarter end.

## Note on running
The first launch of the Claude judges was stopped within minutes because the answer form left out the field for the name
guess. All of its answers were discarded unread and every file was judged again from the start.

## Corrections, added after scoring on 29 December 2026
- The discarded launch above ran for a few seconds, not minutes. It started after these rules were committed, and no session had
  finished.
- **A difference between prompts was missed.** In round 1 the text "Judge as an analyst would have on the day ... use nothing that
  became known later" was in the named and name-only prompts but not in the blind prompt, which also asked for a name guess.
  The blurred prompt has both. So round 1's test 2 changed two things at once, and the fall from the exact to the blurred
  figures mixes the random error with the added instruction. Tests 3 and 4 are not affected: they compare within one kind of prompt.
- Condition 7 removes two sentences, not one.
- Before the rules were first committed, the data reader was tried on Sears Holdings and Macy's. Neither is in the sample.
