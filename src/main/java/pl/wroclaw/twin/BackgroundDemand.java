package pl.wroclaw.twin;

import org.matsim.api.core.v01.Scenario;
import org.matsim.api.core.v01.population.Person;
import org.matsim.api.core.v01.population.Population;
import org.matsim.core.config.Config;
import org.matsim.core.config.groups.ReplanningConfigGroup.StrategySettings;
import org.matsim.core.config.groups.ScoringConfigGroup.ActivityParams;
import org.matsim.core.population.PopulationUtils;

/**
 * Adds cars that stand for traffic missing in the input plans. They are a statistical fit to road counts and not
 * people: one car trip each, in a subpopulation of their own, which can change the route but not the mode or the time.
 */
final class BackgroundDemand {

	static final String SUBPOPULATION = "background";
	/** Activity at both ends of a background trip. It is not scored. */
	static final String ACTIVITY = "background";

	private BackgroundDemand() {
	}

	static void addTo(Scenario scenario, BackgroundDemandConfigGroup settings) {
		if (settings.plansFile == null || settings.plansFile.isBlank()) {
			return;
		}
		Config config = scenario.getConfig();
		Population background = PopulationUtils.readPopulation(settings.plansFile);
		for (Person person : background.getPersons().values()) {
			if (!SUBPOPULATION.equals(PopulationUtils.getSubpopulation(person))) {
				throw new IllegalArgumentException(settings.plansFile + ": " + person.getId() + " is not in subpopulation "
						+ SUBPOPULATION);
			}
			scenario.getPopulation().addPerson(person);
		}
		config.scoring().addActivityParams(new ActivityParams(ACTIVITY).setScoringThisActivityAtAll(false));
		config.replanning().addStrategySettings(new StrategySettings().setStrategyName("BestScore")
				.setSubpopulation(SUBPOPULATION).setWeight(1 - settings.reRouteWeight));
		config.replanning().addStrategySettings(new StrategySettings().setStrategyName("ReRoute")
				.setSubpopulation(SUBPOPULATION).setWeight(settings.reRouteWeight));
	}
}
