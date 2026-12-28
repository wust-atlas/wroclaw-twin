package pl.wroclaw.twin;

import java.util.LinkedHashMap;
import java.util.Map;

import org.matsim.core.config.ReflectiveConfigGroup;

/**
 * Settings of {@link ExtraTravelTimeRouting}. Off by default (empty).
 */
public final class ExtraTravelTimeConfigGroup extends ReflectiveConfigGroup {

	public static final String GROUP_NAME = "extraTravelTime";

	@Parameter
	@Comment("Minutes added to every trip of a teleported mode for access, waiting and egress, e.g. pt:20,ride:10. Empty = off.")
	public String minutes = "";

	public ExtraTravelTimeConfigGroup() {
		super(GROUP_NAME);
	}

	/** mode -> seconds */
	Map<String, Double> seconds() {
		Map<String, Double> result = new LinkedHashMap<>();
		for (String entry : minutes.split(",")) {
			if (entry.isBlank()) {
				continue;
			}
			String[] parts = entry.split(":");
			double value = parts.length == 2 ? Double.parseDouble(parts[1].trim()) : -1;
			if (!(value >= 0)) {
				throw new IllegalArgumentException("extraTravelTime.minutes: expected mode:minutes, got " + entry);
			}
			result.put(parts[0].trim(), 60 * value);
		}
		return result;
	}
}
