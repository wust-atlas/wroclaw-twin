package pl.wroclaw.twin;

import java.util.List;

import org.matsim.api.core.v01.Scenario;
import org.matsim.api.core.v01.population.Leg;
import org.matsim.api.core.v01.population.PlanElement;
import org.matsim.core.config.groups.RoutingConfigGroup.TeleportedModeParams;
import org.matsim.core.router.DefaultRoutingModules;
import org.matsim.core.router.RoutingModule;
import org.matsim.core.router.RoutingRequest;

import jakarta.inject.Inject;
import jakarta.inject.Provider;

/**
 * Teleportation that takes a fixed time longer than distance / speed. MATSim's own has only a speed, so a short trip by
 * public transport takes a few minutes there, although walking to the stop and waiting alone take longer.
 */
final class ExtraTravelTimeRouting implements Provider<RoutingModule> {

	@Inject
	private Scenario scenario;

	private final String mode;
	private final double seconds;

	ExtraTravelTimeRouting(String mode, double seconds) {
		this.mode = mode;
		this.seconds = seconds;
	}

	@Override
	public RoutingModule get() {
		TeleportedModeParams params = scenario.getConfig().routing().getTeleportedModeParams().get(mode);
		if (params == null || params.getTeleportedModeSpeed() == null) {
			throw new IllegalArgumentException("extraTravelTime: " + mode + " has no teleportedModeSpeed");
		}
		RoutingModule teleport = DefaultRoutingModules.createTeleportationRouter(mode, scenario, params);
		return new RoutingModule() {
			@Override
			public List<? extends PlanElement> calcRoute(RoutingRequest request) {
				List<? extends PlanElement> trip = teleport.calcRoute(request);
				for (PlanElement element : trip) {
					if (element instanceof Leg leg && mode.equals(leg.getMode())) {
						double time = leg.getTravelTime().seconds() + seconds;
						leg.setTravelTime(time);
						leg.getRoute().setTravelTime(time);
					}
				}
				return trip;
			}
		};
	}
}
