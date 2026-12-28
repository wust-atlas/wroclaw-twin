package pl.wroclaw.twin;

import org.matsim.core.config.ReflectiveConfigGroup;

/**
 * Settings of {@link BackgroundDemand}. Off by default (no file).
 */
public final class BackgroundDemandConfigGroup extends ReflectiveConfigGroup {

	public static final String GROUP_NAME = "backgroundDemand";

	@Parameter
	@Comment("Plans of the background cars, made by `wroclaw-calib background`, as an absolute path. Empty = off.")
	public String plansFile = "";

	@Parameter
	@Comment("Share of the background agents that look for a new route in an iteration.")
	public double reRouteWeight = 0.15;

	public BackgroundDemandConfigGroup() {
		super(GROUP_NAME);
	}
}
