// Country view and a few cities to jump to (zoomed in enough to search).
export const COUNTRIES: Record<string, { name: string; c: [number, number, number]; cities: [string, number, number][] }> = {
  CH: { name: "Switzerland", c: [46.8, 8.23, 8], cities: [["Zürich", 47.3769, 8.5417], ["Genève", 46.2044, 6.1432], ["Basel", 47.5596, 7.5886], ["Lausanne", 46.5197, 6.6323], ["Bern", 46.948, 7.4474], ["Lugano", 46.0037, 8.9511], ["Luzern", 47.0502, 8.3093], ["St. Gallen", 47.4245, 9.3767]] },
  FR: { name: "France", c: [46.6, 2.4, 6], cities: [["Paris", 48.8566, 2.3522], ["Lyon", 45.764, 4.8357], ["Marseille", 43.2965, 5.3698], ["Toulouse", 43.6047, 1.4442], ["Lille", 50.6292, 3.0573], ["Nice", 43.7102, 7.262], ["Bordeaux", 44.8378, -0.5792], ["Valence", 44.9334, 4.8924]] },
  DE: { name: "Germany", c: [51.1, 10.4, 6], cities: [["Berlin", 52.52, 13.405], ["Hamburg", 53.5511, 9.9937], ["München", 48.1351, 11.582], ["Köln", 50.9375, 6.9603], ["Frankfurt", 50.1109, 8.6821], ["Stuttgart", 48.7758, 9.1829]] },
  AT: { name: "Austria", c: [47.6, 14.1, 7], cities: [["Wien", 48.2082, 16.3738], ["Graz", 47.0707, 15.4395], ["Linz", 48.3069, 14.2858], ["Salzburg", 47.8095, 13.055], ["Innsbruck", 47.2692, 11.4041]] },
  BE: { name: "Belgium", c: [50.6, 4.6, 8], cities: [["Bruxelles", 50.8503, 4.3517], ["Antwerpen", 51.2194, 4.4025], ["Liège", 50.6326, 5.5797], ["Gent", 51.0543, 3.7174]] },
  NL: { name: "Netherlands", c: [52.2, 5.3, 7], cities: [["Amsterdam", 52.3676, 4.9041], ["Rotterdam", 51.9244, 4.4777], ["Den Haag", 52.0705, 4.3007], ["Utrecht", 52.0907, 5.1214]] },
  LU: { name: "Luxembourg", c: [49.8, 6.1, 10], cities: [["Luxembourg", 49.6116, 6.1319], ["Esch-sur-Alzette", 49.4958, 5.9806]] },
  IT: { name: "Italy", c: [42.8, 12.5, 6], cities: [["Milano", 45.4642, 9.19], ["Roma", 41.9028, 12.4964], ["Torino", 45.0703, 7.6869], ["Napoli", 40.8518, 14.2681]] },
  ES: { name: "Spain", c: [40.3, -3.7, 6], cities: [["Madrid", 40.4168, -3.7038], ["Barcelona", 41.3874, 2.1686], ["Valencia", 39.4699, -0.3763], ["Sevilla", 37.3891, -5.9845]] },
  PT: { name: "Portugal", c: [39.6, -8.0, 7], cities: [["Lisboa", 38.7223, -9.1393], ["Porto", 41.1579, -8.6291]] },
  GB: { name: "United Kingdom", c: [54.0, -2.5, 6], cities: [["London", 51.5072, -0.1276], ["Manchester", 53.4808, -2.2426], ["Birmingham", 52.4862, -1.8904], ["Glasgow", 55.8642, -4.2518]] },
  IE: { name: "Ireland", c: [53.4, -8.0, 7], cities: [["Dublin", 53.3498, -6.2603], ["Cork", 51.8985, -8.4756]] },
  MA: { name: "Morocco", c: [31.8, -7.1, 6], cities: [["Casablanca", 33.5731, -7.5898], ["Rabat", 34.0209, -6.8416], ["Marrakech", 31.6295, -7.9811], ["Fès", 34.0181, -5.0078], ["Tanger", 35.7595, -5.834], ["Agadir", 30.4278, -9.5981]] },
  TN: { name: "Tunisia", c: [34.0, 9.5, 7], cities: [["Tunis", 36.8065, 10.1815], ["Sfax", 34.7406, 10.7603], ["Sousse", 35.8256, 10.636]] },
  DZ: { name: "Algeria", c: [28.0, 2.6, 5], cities: [["Alger", 36.7538, 3.0588], ["Oran", 35.6971, -0.6308], ["Constantine", 36.365, 6.6147]] },
};
