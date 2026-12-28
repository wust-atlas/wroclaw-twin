package pl.wroclaw.twin;

import org.matsim.core.config.ReflectiveConfigGroup;

/**
 * Settings of {@link CentreParkingCharge}. Off by default ({@code cost} 0).
 */
public final class CentreParkingConfigGroup extends ReflectiveConfigGroup {

	public static final String GROUP_NAME = "centreParking";

	@Parameter
	@Comment("Charge in money units for each arrival by car in the circle, except at home. 0 = off. "
			+ "It stands for the fee and for the time to find a space and walk, so it is not a tariff.")
	public double cost = 0.0;

	@Parameter
	@Comment("Centre of the circle, in the coordinate system of the network.")
	public double centreX = 0.0;

	@Parameter
	public double centreY = 0.0;

	@Parameter
	@Comment("Radius of the circle in metres.")
	public double radius = 0.0;

	@Parameter
	@Comment("Subpopulation that is charged.")
	public String subpopulation = "person";

	public CentreParkingConfigGroup() {
		super(GROUP_NAME);
	}
}
