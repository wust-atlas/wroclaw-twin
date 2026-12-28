/*
 * MATSimApplication for the Wroclaw scenario.
 *
 * The class layout (extend MATSimApplication, static main, picocli header) follows
 * org.matsim.run.OpenBerlinScenario in matsim-berlin v7.1.1
 * (https://github.com/matsim-scenarios/matsim-berlin, GNU GPL v2). No code is copied from it.
 */
package pl.wroclaw.twin;

import java.util.List;
import java.util.Map;

import org.matsim.api.core.v01.Scenario;
import org.matsim.application.MATSimApplication;
import org.matsim.core.config.Config;
import org.matsim.core.config.ConfigGroup;
import org.matsim.core.config.ConfigUtils;
import org.matsim.core.config.groups.ScoringConfigGroup.ActivityParams;
import org.matsim.core.controler.AbstractModule;
import org.matsim.core.controler.Controler;
import org.matsim.core.events.EventsManagerImpl;
import org.matsim.core.mobsim.qsim.AbstractQSimModule;
import org.matsim.core.mobsim.qsim.qnetsimengine.QNetsimEngineI;
import org.matsim.core.mobsim.qsim.qnetsimengine.SequentialQNetsimEngine;
import org.matsim.core.scoring.functions.ScoringParametersForPerson;

import com.google.inject.Singleton;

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
	protected List<ConfigGroup> getCustomModules() {
		return List.of(new TasteVariationConfigGroup(), new CentreParkingConfigGroup(), new BackgroundDemandConfigGroup(),
				new ExtraTravelTimeConfigGroup());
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

	@Override
	protected void prepareScenario(Scenario scenario) {
		BackgroundDemand.addTo(scenario, ConfigUtils.addOrGetModule(scenario.getConfig(), BackgroundDemandConfigGroup.class));
	}

	@Override
	protected void prepareControler(Controler controler) {
		TasteVariationConfigGroup taste =
				ConfigUtils.addOrGetModule(controler.getConfig(), TasteVariationConfigGroup.class);
		if (!(taste.sigma >= 0)) {
			throw new IllegalArgumentException("tasteVariation.sigma must be 0 or more, is " + taste.sigma);
		}
		if (taste.sigma > 0) {
			controler.addOverridingModule(new AbstractModule() {
				@Override
				public void install() {
					bind(ScoringParametersForPerson.class).to(TasteVariationScoringParameters.class).in(Singleton.class);
				}
			});
		}
		Map<String, Double> extraTime =
				ConfigUtils.addOrGetModule(controler.getConfig(), ExtraTravelTimeConfigGroup.class).seconds();
		if (!extraTime.isEmpty()) {
			controler.addOverridingModule(new AbstractModule() {
				@Override
				public void install() {
					extraTime.forEach((mode, seconds) ->
							addRoutingModuleBinding(mode).toProvider(new ExtraTravelTimeRouting(mode, seconds)));
				}
			});
		}
		if (ConfigUtils.addOrGetModule(controler.getConfig(), CentreParkingConfigGroup.class).cost != 0) {
			controler.addOverridingModule(new AbstractModule() {
				@Override
				public void install() {
					addEventHandlerBinding().to(CentreParkingCharge.class).in(Singleton.class);
				}
			});
		}
		if (controler.getConfig().qsim().getNumberOfThreads() == 1) {
			useOneThread(controler);
		}
	}

	/**
	 * With {@code qsim.numberOfThreads} 1 everything in the mobsim runs in one thread. By default MATSim still hands
	 * the network and the events over to helper threads in every simulated second, which at 1% takes most of the run
	 * time. The results are the same.
	 */
	private static void useOneThread(Controler controler) {
		controler.addOverridingQSimModule(new AbstractQSimModule() {
			@Override
			protected void configureQSim() {
				bind(QNetsimEngineI.class).to(SequentialQNetsimEngine.class).in(Singleton.class);
			}
		});
		if (controler.getConfig().eventsManager().getNumberOfThreads() == null) {
			controler.addOverridingModule(new AbstractModule() {
				@Override
				public void install() {
					bindEventsManager().to(EventsManagerImpl.class).in(Singleton.class);
				}
			});
		}
	}
}
