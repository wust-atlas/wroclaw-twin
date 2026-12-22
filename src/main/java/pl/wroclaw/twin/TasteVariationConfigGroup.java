package pl.wroclaw.twin;

import org.matsim.core.config.ReflectiveConfigGroup;

/**
 * Settings of {@link TasteVariationScoringParameters}. Off by default ({@code sigma} 0).
 */
public final class TasteVariationConfigGroup extends ReflectiveConfigGroup {

	public static final String GROUP_NAME = "tasteVariation";

	@Parameter
	@Comment("Standard deviation (utils) of each person's own deviation from the mode constants. 0 = off: everyone has the same constants.")
	public double sigma = 0.0;

	@Parameter
	@Comment("Comma-separated modes that get a personal deviation.")
	public String modes = "car,pt,bike,ride";

	@Parameter
	@Comment("Subpopulation that gets personal deviations.")
	public String subpopulation = "person";

	@Parameter
	@Comment("Seed of the deviations. Separate from global.randomSeed, so that runs with different seeds simulate the same people.")
	public long seed = 4711;

	public TasteVariationConfigGroup() {
		super(GROUP_NAME);
	}
}
