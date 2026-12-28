package pl.wroclaw.twin;

import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import org.matsim.api.core.v01.Coord;
import org.matsim.api.core.v01.Id;
import org.matsim.api.core.v01.Scenario;
import org.matsim.api.core.v01.TransportMode;
import org.matsim.api.core.v01.events.ActivityStartEvent;
import org.matsim.api.core.v01.events.PersonArrivalEvent;
import org.matsim.api.core.v01.events.PersonMoneyEvent;
import org.matsim.api.core.v01.events.handler.ActivityStartEventHandler;
import org.matsim.api.core.v01.events.handler.PersonArrivalEventHandler;
import org.matsim.api.core.v01.network.Link;
import org.matsim.api.core.v01.population.Person;
import org.matsim.core.api.experimental.events.EventsManager;
import org.matsim.core.population.PopulationUtils;
import org.matsim.core.utils.geometry.CoordUtils;


import jakarta.inject.Inject;

/**
 * Charges residents who park in the centre away from home. Without it the model sees no reason not to drive there,
 * because the network has neither parking fees nor full car parks.
 */
final class CentreParkingCharge implements PersonArrivalEventHandler, ActivityStartEventHandler {

	static final String PURPOSE = "centreParking";

	private final Scenario scenario;
	private final CentreParkingConfigGroup config;
	private final EventsManager events;
	private final Coord centre;
	private final Map<Id<Person>, Boolean> parked = new ConcurrentHashMap<>();

	@Inject
	CentreParkingCharge(Scenario scenario, CentreParkingConfigGroup config, EventsManager events) {
		this.scenario = scenario;
		this.config = config;
		this.events = events;
		this.centre = new Coord(config.centreX, config.centreY);
	}

	@Override
	public void handleEvent(PersonArrivalEvent event) {
		if (!TransportMode.car.equals(event.getLegMode())) {
			return;
		}
		Person person = scenario.getPopulation().getPersons().get(event.getPersonId());
		if (person == null || !config.subpopulation.equals(PopulationUtils.getSubpopulation(person))) {
			return;
		}
		Link link = scenario.getNetwork().getLinks().get(event.getLinkId());
		if (CoordUtils.calcEuclideanDistance(link.getCoord(), centre) <= config.radius) {
			parked.put(event.getPersonId(), true);
		}
	}

	@Override
	public void handleEvent(ActivityStartEvent event) {
		if (parked.remove(event.getPersonId()) != null && !event.getActType().startsWith("home")) {
			events.processEvent(new PersonMoneyEvent(event.getTime(), event.getPersonId(), -config.cost, PURPOSE, null, null));
		}
	}

	@Override
	public void reset(int iteration) {
		parked.clear();
	}
}
