# ASC calibration at 1%, 2026-12-14: method and findings

First attempt to calibrate the mode constants against the KBR 2024 mode-share targets (`targets_v1`, built
with `wroclaw-calib targets`). The targets, the simulated shares and the resulting constants are **not** in
this repository: they are derived from the KBR microdata, which may not be published. The runner script and
raw outputs are kept outside it too.

## Setup

Each trial is a fresh 100-iteration run of the 1% input plans. The config is `config/config_1pct_run.xml`
with three changes (arm A2 of the [selector sweep](2026-12-14-anneal-sweep.md)):

1. For subpopulation `person`, the strategy `BestScore` (weight 0.55) is replaced by `ChangeExpBeta`.
2. In module `scoring`: `brainExpBeta` 0.5.
3. Added module:

```xml
<module name="replanningAnnealer">
	<param name="activateAnnealingModule" value="true"/>
	<parameterset type="AnnealingVariable">
		<param name="annealParameter" value="globalInnovationRate"/>
		<param name="annealType" value="sigmoid"/>
		<param name="subpopulation" value="person"/>
		<param name="startValue" value="0.45"/>
		<param name="endValue" value="0.01"/>
		<param name="halfLife" value="0.5"/>
		<param name="shapeFactor" value="0.1"/>
	</parameterset>
</module>
```

Four chains: two starting points (the constants of `calibration.initial` and those of the config XML) times
two random seeds. A chain keeps its seed. It passes when a trial and two runs with fresh seeds at the same
constants are all within min(1 pp, 10% of target) on every mode. The update rule is
`wroclaw_calib.asc_rule.StepRule`.

## Result

Three of the four chains passed, after 13 to 18 trials. The fourth missed one validation run narrowly and
stopped at the trial limit. 72 completed runs of about 530 s each, 4 in parallel, about 3 hours.

## Findings

- **The starting point matters.** The constants of the config XML start much closer under annealing than the
  Berlin `initial` values and converge faster.
- **Bike and ride are near-perfect substitutes.** Both are teleported, with a per-km disutility of about 0.68
  (bike) and 0.65 (ride), so their split depends almost only on c_bike − c_ride. A change of 0.1 in that
  difference moves the break-even distance by about 3 km, and the slope of ln(bike/ride) is about 20.
  Per-mode updates seesaw; the rule steers the difference and the mean instead. Taste variation would be the
  structural fix.
- **The car constant is not well identified:** the passing chains end 0.24 apart.
- **The tolerance for small shares is about the size of the seed scatter**, so passing bike is partly luck.
- **The rule was changed several times during the session** and runs were resumed from the constants actually
  run, so the trial counts above do not say how fast it converges from scratch. That was tested on
  [2026-12-22](2026-12-22-asc-rule-reliability.md); the rule in the package has changed again since then
  (parity jump, section F there).
