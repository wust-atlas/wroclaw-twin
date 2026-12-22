package pl.wroclaw.twin;

import java.util.Arrays;
import java.util.Map;
import java.util.Set;
import java.util.SplittableRandom;
import java.util.concurrent.ConcurrentHashMap;
import java.util.stream.Collectors;

import org.matsim.api.core.v01.Id;
import org.matsim.api.core.v01.Scenario;
import org.matsim.api.core.v01.population.Person;
import org.matsim.core.config.groups.ScoringConfigGroup;
import org.matsim.core.config.groups.ScoringConfigGroup.ModeParams;
import org.matsim.core.population.PopulationUtils;
import org.matsim.core.scoring.functions.ModeUtilityParameters;
import org.matsim.core.scoring.functions.ScoringParameters;
import org.matsim.core.scoring.functions.ScoringParametersForPerson;
import org.matsim.core.scoring.functions.SubpopulationScoringParameters;

import jakarta.inject.Inject;

/**
 * Mode constants that differ between persons: constant of the config + N(0, sigma), drawn once per person and mode.
 *
 * <p>With equal constants for everyone the choice between two modes depends on trip length alone, and modes with
 * nearly equal cost per km (bike and ride) swap hundreds of trips on a tiny change of a constant.
 *
 * <p>matsim-berlin (GNU GPL v2) has taste variation too. Only the idea is shared; no code is copied from it.
 */
final class TasteVariationScoringParameters implements ScoringParametersForPerson {

	private final SubpopulationScoringParameters base;
	private final Scenario scenario;
	private final TasteVariationConfigGroup taste;
	private final Set<String> modes;
	private final Map<Id<Person>, ScoringParameters> cache = new ConcurrentHashMap<>();

	@Inject
	TasteVariationScoringParameters(Scenario scenario, TasteVariationConfigGroup taste) {
		this.base = new SubpopulationScoringParameters(scenario);
		this.scenario = scenario;
		this.taste = taste;
		this.modes = Arrays.stream(taste.modes.split(",")).map(String::trim).filter(m -> !m.isEmpty())
				.collect(Collectors.toUnmodifiableSet());
	}

	@Override
	public ScoringParameters getScoringParameters(Person person) {
		if (!taste.subpopulation.equals(PopulationUtils.getSubpopulation(person))) {
			return base.getScoringParameters(person);
		}
		return cache.computeIfAbsent(person.getId(), id -> personal(person));
	}

	private ScoringParameters personal(Person person) {
		ScoringConfigGroup scoring = scenario.getConfig().scoring();
		ScoringConfigGroup.ScoringParameterSet params = scoring.getScoringParameters(taste.subpopulation);
		ScoringParameters.Builder builder = new ScoringParameters.Builder(scoring, params,
				base.getScoringParameters(person).utilParams, scenario.getConfig().scenario());
		for (String mode : modes) {
			ModeParams m = params.getModes().get(mode);
			if (m == null) {
				throw new IllegalArgumentException("tasteVariation: no scoring parameters for mode " + mode);
			}
			builder.setModeParameters(mode, new ModeUtilityParameters.Builder(m)
					.setConstant(m.getConstant() + taste.sigma * deviation(person.getId().toString(), mode, taste.seed)).build());
		}
		return builder.build();
	}

	/** Standard normal value that depends only on its arguments. */
	static double deviation(String person, String mode, long seed) {
		long hash = seed;
		for (char c : (person + "|" + mode).toCharArray()) {
			hash = (hash ^ c) * 0x100000001b3L;
		}
		return new SplittableRandom(hash).nextGaussian();
	}
}
