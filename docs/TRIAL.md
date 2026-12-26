# Private historical engineering study · protocol 22A

This exploratory study checks a private desktop pipeline using Rohan Rao's daily NIFTY-50 archive through April 2021. It is a fixed basket selected from the published archive and carries survivorship and revision bias. This is a separate experiment from E02. It cannot certify event lift, intraday skill, current accuracy or paper eligibility.

Use 20 symbols in the pinned archive with sessions common to all names. Origin features use the within-session open-to-close return, high-low range relative to the open, and five-session mean of within-session returns. The target is the following observed session's open-to-close move in three classes with a fixed 0.2% neutral band. Avoid overnight price ratios. Split both endpoints of an example into the same period and remove the first four feature origins in each period.

Fit in 2018–2019, calibrate January–June 2020, check July–December 2020 and score once for January–April 2021. No feature tuning on final scores. Use one pooled logistic model with 20 epochs plus an auxiliary ridge mean. Compare log loss with training class frequencies. Average paired log loss differences equally over sessions. Report 95% intervals using 10,000 moving-block draws at lengths 5 and 10 with seed 42. Require at least 60 days and 95% coverage for reporting the intervals. Retire the period after scoring. Repeat runs are reproductions, never independent evidence.

## Retired result

The fixed basket contained 16,460 daily rows on 823 common dates. Training used 9,720 examples and calibration used 2,360. The final window produced 1,500 matched cases over 75 days. Candidate log loss was 0.939205 and the class-frequency comparator scored 0.942543. Lower is better. The paired reduction was 0.003338. The five-day interval was [−0.003059, 0.010936] and the ten-day interval was [−0.000067, 0.010686]. Both include zero. The outcome is inconclusive.

Protocol 22A is retired. The digest is 053430657a4e3ce2b8f1e8a5954de1a3a815fc66452fba875f9eb3ebd071463a. Reproductions verify the complete dataset digest and protocol before scoring. No raw data, weights or trading instructions accompany this record.
