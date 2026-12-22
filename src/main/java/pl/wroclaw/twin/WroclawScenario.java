/*
 * MATSimApplication for the Wroclaw scenario.
 *
 * The class layout (extend MATSimApplication, static main, picocli header) follows
 * org.matsim.run.OpenBerlinScenario in matsim-berlin v7.1.1
 * (https://github.com/matsim-scenarios/matsim-berlin, GNU GPL v2). No code is copied from it.
 */
package pl.wroclaw.twin;

import java.util.List;

import org.matsim.application.MATSimApplication;
import org.matsim.core.config.Config;
import org.matsim.core.config.groups.ScoringConfigGroup.ActivityParams;

import picocli.CommandLine;

/**
 * Runs the scenario config. Gives the command line that the matsim-tools calibration uses:
 * <pre>
 * java -jar wroclaw-matsim.jar run --config CFG --yaml PARAMS.yaml --output DIR --runId ID [--config:module.param=value ...]
 * </pre>
 * The short form {@code java -jar wroclaw-matsim.jar CFG.xml} means {@code run --config CFG.xml}.
 */
@CommandLine.Command(header = ":: Wroclaw Scenario ::", version = WroclawScenario.VERSION,
		mixinStandardHelpOptions = true, showDefaultValues = true)
public class WroclawScenario extends MATSimApplication {

	public static final String VERSION = "0.1";

	/** Activity types of the input plans. An activity is named type_seconds, e.g. work_28800. */
	private static final List<String> ACTIVITY_TYPES =
			List.of("home", "work", "education", "shopping", "leisure", "escort", "other", "outside");
	private static final int DURATION_STEP_S = 600;
	private static final int MAX_DURATION_S = 86400;

	public static void main(String[] args) {
		if (args.length == 1 && args[0].endsWith(".xml")) {
			args = new String[]{"run", "--config", args[0]};
		}
		MATSimApplication.run(WroclawScenario.class, args);
	}

	@Override
	protected Config prepareConfig(Config config) {
		// Scoring needs one entry per activity name. They are regular, so they are generated here
		// and not listed in the config XML. Everything else lives in the XML or the --yaml params.
		for (String type : ACTIVITY_TYPES) {
			for (int seconds = DURATION_STEP_S; seconds <= MAX_DURATION_S; seconds += DURATION_STEP_S) {
				config.scoring().addActivityParams(new ActivityParams(type + "_" + seconds).setTypicalDuration(seconds));
			}
		}
		return config;
	}
}
