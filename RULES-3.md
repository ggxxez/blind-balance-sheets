# Round 3 rules: a forecast that cannot be remembered

Written on 30 December 2026, before any company was selected. The forecast window is 1 January to 31 December 2027.

A first draft was reviewed by two AI reviewers before use. It would have drawn 300 companies, and past years suggest that only about 6
of them would have filed, too few to decide anything. The rules below take every eligible company instead.

## Why
Every outcome in rounds 1 and 2 happened before the model was trained, so memory could never be ruled out. Nothing that happens
in 2027 can be in its training data.

## Companies
Every company that meets all of these on 30 December 2026. There is no random draw.
- Files 10-Ks with the SEC, wherever it is based, under a known industry code other than finance (SIC 6000-6999).
- Total assets of at least $100m and revenue of at least $50m in the latest 10-K, filed in the last 400 days.
- Key figures, and at least one debt or interest figure, present in the SEC's structured data.
- At least two of four signs of stress in that 10-K: a net loss, current liabilities above current assets, operating income below
  interest expense, liabilities above 90% of assets. Where only net interest is reported, net interest is used. A missing interest
  figure counts as zero.
- Still reporting: a 10-K or 10-Q in the last 150 days and no Form 15 since the 10-K.
- No bankruptcy reported to the SEC (8-K Item 1.03) in the last three years.
- One company per group: among companies with the same 10-K, the same revenue or the same business phone number, the one with the
  largest assets is kept.

The rules were tried on past years by the reviewers. Among eligible companies, 12 to 32 a year reported a bankruptcy, some of them
only a relative's.

## Forecasts
The probability that the company itself files a petition under Chapter 7 or Chapter 11 in the window. Up to 25 companies per session, one
file per session, no tools, neutral file names, logs checked as before.

1. **named**: name, exact figures for three years, and the latest quarterly balance sheet. The model may use everything it
   knows up to today. It has no search.
2. **hidden**: the same figures blurred as in round 2, an industry label and no name. It is also asked to guess the name.

Claude Opus 5.6 (high effort) and gpt-oss:20b do both. If gpt-oss returns an incomplete answer twice, seeds 618 and then 619 are
used, and this is recorded in the sealed file.

Two simple rules are the opponents: Altman Z'' and liabilities over assets. Both use the latest quarterly balance sheet where there is one,
with operating income from the 10-K. For the hidden condition both use the blurred figures.

## Sealing
Names, figures, prompts, forecasts, these rules and fingerprints of the code are sealed in one file before 1 January 2027. Published now:
its SHA-256 fingerprint, a separate salted fingerprint for each company, and overall numbers. The fingerprint is also stamped with
OpenTimestamps, so its date does not rest on this repository. A private copy is kept off the author's computer.

The names stay sealed because the companies are alive and a public list of bankruptcy odds could harm them. At the final scoring, the
rows of companies that filed are opened. The others are published by code, without names.

## Outcome
- A company counts as filed on the date its own petition reaches the court. A prepackaged case counts on that date too.
- An involuntary petition counts only if the court grants it or the company consents.
- A relative's filing, Chapter 15 and foreign proceedings do not count. They are listed.
- Companies in one jointly administered case count once: the largest is kept and the others leave the scoring.
- A petition dated before 1 January 2027 removes the company from all scores.
- A company that is bought or stops reporting stays in as not filed unless it files a petition. One extra scoring without such companies is
  shown as description.
- Every reported case and every company that goes quiet is checked against a court or company source. The list of outcomes is fingerprinted
  and committed before scoring.

## Scoring
- Not before 31 January 2028, so that late reports arrive. A look after 30 June 2027 gives only the number of filings.
- AUC as before. Intervals: 10,000 bootstrap draws, filed and not-filed companies resampled separately.
- **Test 5**: does named Claude, with everything it knows, beat both simple rules? Yes only if both 95% intervals of the difference in
  AUC are above zero.
- **Test 6**: does hidden Claude, with figures alone, beat both simple rules on the same blurred figures? Yes only if this holds for
  all companies and again without those it named correctly.
- **At least 10 filings are needed.** If there are fewer by 31 December 2027, the window for both tests becomes 1 January 2027 to 30 June
  2028, scored after 31 July 2028. If there are still fewer than 10, the tests stay undecided for good. While undecided, only the
  number of filings is published.
- Description: expected against actual filings for 2027, gpt-oss:20b, Altman Z'' from the 10-K alone, and Chapter 11 alone.
- The result is published whatever it is.

## Comparison with the past
Rounds 1 and 2 differ from this round in too many ways for a fall in the score to prove anything about memory. The plan is to run this
same procedure in early 2027 as if on 30 December 2024, for outcomes in 2025 that the model may remember, and to compare its lead
over the simple rules in both years. Until that is done, no conclusion about memory will be drawn from round 3.

## Known limits
- Only a lead of about 0.15 in AUC is likely to be detected, so "not shown" does not mean "equal". The two tests are not corrected
  for being two.
- The stress screen removes much of what Altman Z'' measures. In the reviewers' trial on 2026 its AUC fell from about 0.82 among all
  companies to 0.66 among the stressed ones, so these scores do not apply to companies in general.
- A net loss and operating income below interest are nearly the same sign, and most of the companies qualify through those two.
- The named model may know of trouble reported up to its training cut-off. That is fair knowledge, not hindsight.
- Until the file is opened, others can check that it was not changed, but not that the companies were chosen by these rules.

## Amendments
- 30 December 2026, before sealing: after 35 of 46 files, gpt-oss left 2 of 25 companies out of one file, and seeds 618 and 619 did not
  help. A file that stays incomplete under every seed is now asked again in two halves with the same instructions, split further
  if needed. The incomplete answers are not used, and the sealed file records which files were split. No outcome was known. The Claude
  forecasts were already complete and are not affected.
- 30 December 2026, before sealing: AI reviewers rehearsed the sealing and scoring on a copy. No outcome was known, the Claude
  forecasts were complete, and no figure or forecast was changed.
  - **Codes.** The internal numbers follow the SEC's company numbers, so odds published under them would have given the names away.
    Each company now gets a random public code. Its name, its odds and its ratios have separate salted fingerprints.
  - **Rows of companies that did not file will not be published**, not even by code. Someone who asks the same models again could
    guess whose odds they are, above all for the highest ones. Their results are published only in groups: how many companies got
    0-1%, 1-2%, 2-5%, 5-10%, 10-20% or more than 20%, and how many of them filed. Name and odds are opened for the companies that
    filed. Repeating the tests in full therefore needs the sealed file, which can be shown privately to a checker.
  - **Test 6** needs at least 10 filings among the companies Claude did not name correctly, as well as among all. If 2027 brings
    fewer, Test 6 alone uses the window to 30 June 2028, and until then only the number of filings is published for it. If there are
    still fewer than 10, it stays undecided. Test 5 does not wait for it. Rows are opened only when neither test is waiting.
  - **Named correctly** also includes a company's former names and names whose only distinctive word is very short. This adds a few
    companies that the old check missed. Words already given in the industry label do not count. The list is in the sealed file.
  - **Chapter 11 alone** leaves Chapter 7 filers out of the scoring. The extra scoring without companies that were bought or stopped
    reporting leaves out only those that did not file.
  - **Known data errors, left as they are** because the forecasts were made on them. For four companies the SEC data hold another
    item under the equity tag, so equity and liabilities are wrong in at least one column. One more mixes restated and original
    figures in its oldest column. For two, the quarter shown is not the newest. All found so far are listed in the sealed file.
  - **An incomplete quarter counts as none** for both simple rules. This concerns two companies.
  - **Correction to the last known limit.** Until rows are opened, others can check only the date of the fingerprint and that it
    has not changed.
