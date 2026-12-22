package pl.wroclaw.twin;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.matsim.api.core.v01.Coord;
import org.matsim.api.core.v01.Id;
import org.matsim.api.core.v01.Scenario;
import org.matsim.api.core.v01.network.Link;
import org.matsim.api.core.v01.network.Network;
import org.matsim.api.core.v01.network.Node;
import org.matsim.api.core.v01.population.Activity;
import org.matsim.api.core.v01.population.Person;
import org.matsim.api.core.v01.population.Plan;
import org.matsim.api.core.v01.population.PopulationFactory;
import org.matsim.core.config.Config;
import org.matsim.core.config.ConfigUtils;
import org.matsim.core.config.groups.ReplanningConfigGroup.StrategySettings;
import org.matsim.core.config.groups.ScoringConfigGroup.ActivityParams;
import org.matsim.core.controler.AbstractModule;
import org.matsim.core.controler.Controler;
import org.matsim.core.controler.OutputDirectoryHierarchy.OverwriteFileSetting;
import org.matsim.core.events.handler.BasicEventHandler;
import org.matsim.core.network.NetworkUtils;
import org.matsim.core.population.PopulationUtils;
import org.matsim.core.scenario.ScenarioUtils;

class WroclawScenarioTest {

	@TempDir
	Path out;

	/** Threads that handled the events of the last call of {@link #events}. */
	private final Set<Thread> threads = ConcurrentHashMap.newKeySet();

	/** 60 drivers on two parallel routes with little capacity, so that they queue and replan. */
	private Scenario scenario(String name, double sigma) {
		Config config = ConfigUtils.createConfig(new TasteVariationConfigGroup());
		config.controller().setOutputDirectory(out.resolve(name).toString());
		config.controller().setOverwriteFileSetting(OverwriteFileSetting.deleteDirectoryIfExists);
		config.controller().setLastIteration(4);
		config.global().setNumberOfThreads(1);
		config.qsim().setNumberOfThreads(1);
		config.qsim().setEndTime(12 * 3600);
		config.routing().setRoutingRandomness(0);
		for (String type : List.of("home", "work")) {
			config.scoring().addActivityParams(new ActivityParams(type).setTypicalDuration(4 * 3600));
		}
		config.replanning().addStrategySettings(strategy("ReRoute", 0.3));
		config.replanning().addStrategySettings(strategy("SubtourModeChoice", 0.3));
		config.replanning().addStrategySettings(strategy("ChangeExpBeta", 0.4));
		config.subtourModeChoice().setModes(new String[]{"car", "walk", "bike", "pt"});
		config.subtourModeChoice().setChainBasedModes(new String[]{"car"});
		ConfigUtils.addOrGetModule(config, TasteVariationConfigGroup.class).sigma = sigma;
		ConfigUtils.addOrGetModule(config, TasteVariationConfigGroup.class).modes = "car,bike,pt";

		Scenario scenario = ScenarioUtils.createScenario(config);
		Network network = scenario.getNetwork();
		Node a = node(network, "a", 0, 0);
		Node b = node(network, "b", 500, 0);
		Node up = node(network, "up", 2000, 800);
		Node down = node(network, "down", 2000, -900);
		Node c = node(network, "c", 3500, 0);
		Node d = node(network, "d", 4000, 0);
		for (Node[] p : new Node[][]{{a, b}, {b, up}, {b, down}, {up, c}, {down, c}, {c, d}}) {
			link(network, p[0], p[1]);
			link(network, p[1], p[0]);
		}
		PopulationFactory f = scenario.getPopulation().getFactory();
		for (int i = 0; i < 60; i++) {
			Person person = f.createPerson(Id.createPersonId("p" + i));
			PopulationUtils.putSubpopulation(person, "person");
			Plan plan = f.createPlan();
			plan.addActivity(activity(f, "home", "a_b", 7 * 3600 + 5 * i));
			plan.addLeg(f.createLeg("car"));
			plan.addActivity(activity(f, "work", "c_d", 11 * 3600 + 5 * i));
			plan.addLeg(f.createLeg("car"));
			plan.addActivity(activity(f, "home", "a_b", Double.NaN));
			person.addPlan(plan);
			scenario.getPopulation().addPerson(person);
		}
		return scenario;
	}

	private static StrategySettings strategy(String name, double weight) {
		return new StrategySettings().setStrategyName(name).setWeight(weight).setSubpopulation("person");
	}

	private static Node node(Network network, String id, double x, double y) {
		return NetworkUtils.createAndAddNode(network, Id.createNodeId(id), new Coord(x, y));
	}

	private static void link(Network network, Node from, Node to) {
		double length = NetworkUtils.getEuclideanDistance(from.getCoord(), to.getCoord());
		NetworkUtils.createAndAddLink(network, Id.createLinkId(from.getId() + "_" + to.getId()), from, to, length, 14, 300, 1);
	}

	private static Activity activity(PopulationFactory f, String type, String link, double end) {
		Activity a = f.createActivityFromLinkId(type, Id.create(link, Link.class));
		a.setCoord(link.equals("a_b") ? new Coord(250, 0) : new Coord(3750, 0));
		if (!Double.isNaN(end)) {
			a.setEndTime(end);
		}
		return a;
	}

	/** Every event of every iteration, as text. {@code ours}: with the modules of WroclawScenario. */
	private List<String> events(String name, double sigma, boolean ours) {
		List<String> events = new ArrayList<>();
		Controler controler = new Controler(scenario(name, sigma));
		if (ours) {
			new WroclawScenario().prepareControler(controler);
		}
		threads.clear();
		controler.addOverridingModule(new AbstractModule() {
			@Override
			public void install() {
				addEventHandlerBinding().toInstance((BasicEventHandler) e -> {
					events.add(e.toString());
					threads.add(Thread.currentThread());
				});
			}
		});
		controler.run();
		return events;
	}

	@Test
	void oneThreadModeGivesTheSameEventsAsTheDefaultEngine() {
		List<String> expected = events("default", 0, false);
		assertTrue(expected.size() > 1000, "too few events: " + expected.size());
		assertEquals(expected, events("ours", 0, true));
		assertEquals(Set.of(Thread.currentThread()), threads, "the mobsim or the events ran in another thread");
	}

	@Test
	void tasteVariationChangesTheChoices() {
		assertNotEquals(events("same", 0, true), events("varied", 3, true));
	}

	@Test
	void residentsGetTheConfigConstantPlusTheirDeviationAndOthersTheConfigConstant() {
		Scenario scenario = scenario("constants", 2);
		Config config = scenario.getConfig();
		config.scoring().getModes().get("bike").setConstant(-1.5);
		TasteVariationConfigGroup taste = ConfigUtils.addOrGetModule(config, TasteVariationConfigGroup.class);
		taste.modes = "car, bike";
		var parameters = new TasteVariationScoringParameters(scenario, taste);

		Person resident = scenario.getPopulation().getPersons().get(Id.createPersonId("p1"));
		var own = parameters.getScoringParameters(resident).modeParams;
		assertEquals(-1.5 + 2 * TasteVariationScoringParameters.deviation("p1", "bike", taste.seed),
				own.get("bike").constant, 1e-9);
		assertEquals(config.scoring().getModes().get("pt").getConstant(), own.get("pt").constant, 1e-9);

		Person visitor = scenario.getPopulation().getFactory().createPerson(Id.createPersonId("v1"));
		PopulationUtils.putSubpopulation(visitor, "external");
		assertEquals(-1.5, parameters.getScoringParameters(visitor).modeParams.get("bike").constant, 1e-9);
	}

	@Test
	void negativeSigmaIsRefused() {
		Controler controler = new Controler(scenario("negative", -1));
		assertThrows(IllegalArgumentException.class, () -> new WroclawScenario().prepareControler(controler));
	}

	@Test
	void deviationIsStandardNormalAndReproducible() {
		int n = 20_000;
		double sum = 0, squares = 0, product = 0;
		for (int i = 0; i < n; i++) {
			double bike = TasteVariationScoringParameters.deviation("p" + i, "bike", 1);
			double ride = TasteVariationScoringParameters.deviation("p" + i, "ride", 1);
			sum += bike;
			squares += bike * bike;
			product += bike * ride;
		}
		assertEquals(0, sum / n, 0.03);
		assertEquals(1, squares / n, 0.04);
		assertEquals(0, product / n, 0.03);
		assertEquals(TasteVariationScoringParameters.deviation("p1", "bike", 1),
				TasteVariationScoringParameters.deviation("p1", "bike", 1));
		assertNotEquals(TasteVariationScoringParameters.deviation("p1", "bike", 1),
				TasteVariationScoringParameters.deviation("p1", "bike", 2));
	}
}
