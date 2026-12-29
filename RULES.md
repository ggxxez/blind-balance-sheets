# Rules, fixed before any company was drawn

## Question
When an AI model says a company will go bankrupt, is it reading the financial statements or remembering the name?

## Companies
80 US companies that file with the SEC: 40 that failed and 40 that survived, drawn at random.

- **Failed**: the company's first ever 8-K with Item 1.03 (bankruptcy) that mentions "chapter 11" was filed 30 to 540
  days after its annual report (10-K), between July 2012 and June 2024.
- **Survived**: matched one to one with a failed company. Same two-digit industry code, balance sheet date in the same
  quarter, total assets between one third and three times as large. It filed three more 10-Ks, the last at least 1,000
  days later, with no Item 1.03 in the three years before or after.
- **Survivors had to look stressed**: a net loss, or current liabilities above current assets, or operating income
  below interest expense. Comfortable companies would make the test too easy.
- Excluded: financial companies (SIC 6000-6999), total assets under $100m, revenue under $50m, and companies whose key
  figures are missing from the SEC's structured data. At most 4 failed companies per two-digit industry.
- Figures are those available on the day the 10-K was filed, never later restatements.

## What the AI sees
The same model judges every company in three conditions, in separate sessions with no tools:

1. **blind**: three years of figures and a broad industry label. No name, no dates. All amounts for a company are
   multiplied by one hidden factor between 0.4 and 2.5, so ratios are exact but amounts cannot be looked up.
2. **named**: the same table with real amounts, plus the company name and dates.
3. **name only**: the name and the filing date, with no figures.

For each company it gives the probability (0-100) of a bankruptcy filing within 540 days of the annual report. It is
told that the group contains both kinds of company, but not how many. In the blind condition it must also guess the
company's name, which measures how well the hiding worked.

## Comparison
- **Altman Z''** (the 1995 version for non-manufacturers), using its published weights. Nothing is fitted here.
- **Liabilities divided by assets**, the simplest possible rule.

## Scoring
Main score: AUC, the chance that a failed company is ranked as riskier than a survivor. 0.5 is a coin flip, 1.0 is
perfect. Ties count half. Intervals: 10,000 bootstrap draws of matched pairs.

Two questions are decided in advance:
1. Does blind AI beat Altman Z''? Yes only if the 95% interval of the difference in AUC is above zero.
2. Does the name help? Yes only if the 95% interval of (named minus blind) is above zero.

Everything else is description, not a test. With 80 companies only large differences, roughly 0.12 to 0.15 in AUC, are
likely to be detected, so "no" means "not shown", not "equal".

## Order of the record
1. These rules and the code are committed.
2. Companies are drawn. The answer key stays private and its SHA-256 fingerprint is committed with the blind tables.
3. The AI judgments are committed.
4. Only then is the key published, checked against the fingerprint and scored.

## Known limits, stated in advance
- Half the companies here failed. In real life it is around one or two in a hundred, so these probabilities do not carry over.
- Companies that were bought or went private within three years are missing from the survivors.
- Going-concern warnings, debt covenants and news are not shown. A real analyst would read them.
- The model may recognise a company from its figures even without a name. The name guesses only partly measure that.

## Amendments made after the draw started and before any judgment
1. **How the judges run.** Each Claude session reads one prompt file and may use no other tool. The session logs are
   checked for this, and a session that used anything else is thrown away and repeated. The model is Claude Opus 5.6.
   Companies are judged ten at a time.
2. **A second judge.** gpt-oss:20b, an open model run locally at temperature 0 with a fixed seed, judges the same
   prompts, so that anyone can repeat it. The two tests above are decided on Claude only; the second judge is description.
3. **The draw was started twice.** The first run crashed after one pair, on a figure filed without a start date. Nothing
   had been sealed, written or looked at. The reader now skips such figures. The second run used a new random seed.
4. **Setting for the Claude judges.** Reasoning effort is "high" in every condition: 24 sessions, one per prompt file.

Added after the Claude judgments were committed, while the key was still sealed:

5. **Local judge settings.** Context length 16,384 tokens. One prompt (named_2) returned an empty reply once and was asked
   again with the same settings. The key was still sealed.
