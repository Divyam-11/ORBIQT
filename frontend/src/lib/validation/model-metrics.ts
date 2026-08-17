export const VALIDATION_FEATURES = [
  ["slant_range_km", "Slant range", "km", "Dataset-defined", "Station-to-spacecraft geometry"],
  ["elevation_deg", "Elevation", "°", "Dataset-defined", "Look angle above the horizon"],
  ["rain_rate_mmh", "Rain rate", "mm/h", "Dataset-defined", "Weather attenuation condition"],
  ["humidity", "Relative humidity", "%", "Dataset-defined", "Atmospheric moisture condition"],
  ["cloud_cover", "Cloud cover", "%", "Dataset-defined", "Atmospheric/cloud condition"],
  ["f107_flux", "F10.7 solar flux", "sfu", "Dataset-defined", "Solar activity proxy"],
  ["k_index", "K-index", "index", "Dataset-defined", "Geomagnetic activity proxy"],
] as const;
