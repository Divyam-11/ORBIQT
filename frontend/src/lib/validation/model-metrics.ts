export const MODEL_METRICS = {
  ndcg: 0.9969,
  kendallTau: 0.9802,
  totalPasses: 1143,
  trainingPasses: 914,
  blindTestPasses: 229,
  source: "backend/evaluation_report.txt",
} as const;

export const VALIDATION_FEATURES = [
  ["slant_range_km", "Slant range", "km", "699.47–2,565.24", "Station-to-spacecraft geometry"],
  ["elevation_deg", "Elevation", "°", "5.00–88.84", "Look angle above the horizon"],
  ["rain_rate_mmh", "Rain rate", "mm/h", "0.00–10.40", "Weather attenuation condition"],
  ["humidity", "Relative humidity", "%", "12.00–100.00", "Atmospheric moisture condition"],
  ["cloud_cover", "Cloud cover", "%", "0.00–100.00", "Atmospheric/cloud condition"],
  ["f107_flux", "F10.7 solar flux", "sfu", "135.00", "Solar activity proxy"],
  ["k_index", "K-index", "index", "2.00", "Geomagnetic activity proxy"],
] as const;
