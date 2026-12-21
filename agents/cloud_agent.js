export async function refreshTripAgentData(trip) {
  for (const day of trip.days) {
    const city = day.cities?.[0] || trip.cities[0];
    if (!city) continue;
    try {
      const params = new URLSearchParams({
        name: city.name, count: "1", language: "en", format: "json",
      });
      const geoResponse = await fetch(`https://geocoding-api.open-meteo.com/v1/search?${params}`);
      if (!geoResponse.ok) throw new Error(`Geocoding HTTP ${geoResponse.status}`);
      const location = (await geoResponse.json()).results?.[0];
      if (!location) throw new Error("No location result");
      const weatherParams = new URLSearchParams({
        latitude: location.latitude,
        longitude: location.longitude,
        daily: "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        timezone: "auto",
        start_date: day.date,
        end_date: day.date,
      });
      const response = await fetch(`https://api.open-meteo.com/v1/forecast?${weatherParams}`);
      if (!response.ok) throw new Error(`Weather HTTP ${response.status}`);
      const daily = (await response.json()).daily;
      if (daily?.time?.length) {
        day.weather_summary = `${daily.temperature_2m_min[0]}–${daily.temperature_2m_max[0]}°C, precipitation ${daily.precipitation_probability_max[0]}%`;
        day.packing_tip = Number(daily.precipitation_probability_max[0]) >= 40
          ? "Pack rain protection and a light waterproof layer."
          : "Bring comfortable layers and check conditions before heading out.";
      }
    } catch (error) {
      day.weather_summary = "Forecast unavailable";
      day.packing_tip ||= "Check a local forecast before travel.";
      console.warn("Weather refresh failed", error);
    }
    if (!day.destination_brief) {
      try {
        const response = await fetch(
          `https://en.wikipedia.org/api/rest_v1/page/summary/${encodeURIComponent(city.name)}`
        );
        if (response.ok) {
          const payload = await response.json();
          day.destination_brief = payload.extract || "";
          day.brief_source_url = payload.content_urls?.desktop?.page || "";
        }
      } catch (error) {
        day.destination_brief = `Explore ${city.name}; verify current visitor information before travel.`;
      }
    }
  }
  return trip;
}
