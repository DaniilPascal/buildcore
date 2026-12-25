(function () {
  function initMap() {
    const mapNode = document.getElementById("store-map");
    if (!mapNode || typeof L === "undefined") return;

    const coords = [55.751244, 37.618423];
    const map = L.map(mapNode, { attributionControl: false }).setView(coords, 14);

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "",
    }).addTo(map);

    L.marker(coords)
      .addTo(map)
      .bindPopup("<strong>BuildCore</strong><br>ул. Технопарковая, 7")
      .openPopup();
  }

  async function loadWeather() {
    const node = document.getElementById("store-weather");
    if (!node) return;
    try {
      const response = await fetch(
        "https://api.open-meteo.com/v1/forecast?latitude=55.751244&longitude=37.618423&current_weather=true&timezone=Europe%2FMoscow"
      );
      if (!response.ok) throw new Error("Weather unavailable");
      const data = await response.json();
      const current = data.current_weather;
      if (!current) throw new Error("No weather data");
      node.textContent =
        "Москва: " + Math.round(current.temperature) + " °C, ветер " +
        Math.round(current.windspeed) + " км/ч. Данные Open-Meteo.";
      node.className = "";
    } catch (error) {
      node.textContent = "Не удалось загрузить погоду. Попробуйте обновить страницу позже.";
      node.className = "muted";
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    initMap();
    loadWeather();
  });
})();
