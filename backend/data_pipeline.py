import pandas as pd
import numpy as np
import requests
from skyfield.api import Topos, load, EarthSatellite
from datetime import timedelta
import os
import math

# Constants
PATIALA_LAT = 30.3398
PATIALA_LON = 76.3869
ELEVATION_M = 250.0 

KU_BAND_FREQ_GHZ = 12.0
EIRP_DBW = 50.0
G_T_DBK = 15.0
BANDWIDTH_HZ = 36e6

def calculate_fspl(slant_range_km, freq_ghz):
    return 20 * np.log10(slant_range_km) + 20 * np.log10(freq_ghz) + 92.45

def calculate_atmospheric_attenuation(lat, lon, freq_ghz, elevation_angle, rain_rate, humidity):
    k = 0.0188
    alpha = 1.15
    gamma_r = k * (rain_rate ** alpha)
    
    if elevation_angle <= 0:
        elevation_angle = 0.1
    L_e = 5.0 / np.sin(np.radians(elevation_angle)) 
    L_rain = gamma_r * L_e
    
    L_gas = 0.5 * (humidity / 100.0) / np.sin(np.radians(elevation_angle))
    
    return L_rain + L_gas

def calculate_snr(fspl, l_atm):
    k_boltzmann_db = -228.6
    bandwidth_db = 10 * np.log10(BANDWIDTH_HZ)
    return EIRP_DBW - fspl - l_atm + G_T_DBK - k_boltzmann_db - bandwidth_db

def get_historical_weather(lat, lon, start_date, end_date):
    url = f"https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}&start_date={start_date}&end_date={end_date}&hourly=rain,relative_humidity_2m,cloud_cover"
    res = requests.get(url)
    if res.status_code == 200:
        data = res.json()
        df = pd.DataFrame({
            'time': pd.to_datetime(data['hourly']['time']),
            'rain_rate': data['hourly']['rain'],
            'humidity': data['hourly']['relative_humidity_2m'],
            'cloud_cover': data['hourly']['cloud_cover']
        })
        df.set_index('time', inplace=True)
        # CRITICAL FIX: Interpolate hourly weather to minute-by-minute so XGBoost pairwise ranker 
        # sees variance within the 15-minute pass window!
        df_minute = df.resample('1min').interpolate(method='linear')
        return df_minute
    return pd.DataFrame()

def generate_historical_dataset():
    ts = load.timescale()
    line1 = '1 39634U 14016A   23245.50000000  .00000000  00000-0  00000-0 0  9997'
    line2 = '2 39634  98.1800  40.0000 0001000   0.0000 360.0000 14.59000000500005'
    satellite = EarthSatellite(line1, line2, 'SENTINEL-1A', ts)
    
    ground_station = Topos(latitude_degrees=PATIALA_LAT, longitude_degrees=PATIALA_LON, elevation_m=ELEVATION_M)
    
    # Use full year 2023 for vast data scale
    start_date = '2023-01-01'
    end_date = '2023-12-31'
    
    print("Fetching and interpolating historical weather (1 Year)...")
    weather_df = get_historical_weather(PATIALA_LAT, PATIALA_LON, start_date, end_date)
    
    t0 = ts.utc(2023, 1, 1)
    t1 = ts.utc(2023, 12, 31)
    t, events = satellite.find_events(ground_station, t0, t1, altitude_degrees=10.0)
    
    records = []
    pass_id = 0
    
    print("Simulating minute-by-minute orbital passes...")
    for ti, event in zip(t, events):
        if event == 0: 
            pass_start = ti
            pass_id += 1
        elif event == 2: 
            pass_end = ti
            current_time = pass_start.utc_datetime().replace(second=0, microsecond=0)
            end_time = pass_end.utc_datetime()
            
            while current_time <= end_time:
                sky_t = ts.utc(current_time.year, current_time.month, current_time.day, 
                              current_time.hour, current_time.minute, current_time.second)
                topocentric = (satellite - ground_station).at(sky_t)
                alt, az, distance = topocentric.altaz()
                
                try:
                    if not weather_df.empty:
                        # Extract exact minute string without timezone to match interpolated index
                        w = weather_df.loc[current_time.replace(tzinfo=None)]
                        rain = float(w['rain_rate'])
                        hum = float(w['humidity'])
                        cloud = float(w['cloud_cover'])
                    else:
                        rain, hum, cloud = 0, 50, 0
                except KeyError:
                    rain, hum, cloud = 0, 50, 0
                
                if distance.km > 0 and alt.degrees > 0:
                    fspl = calculate_fspl(distance.km, KU_BAND_FREQ_GHZ)
                    l_atm = calculate_atmospheric_attenuation(PATIALA_LAT, PATIALA_LON, KU_BAND_FREQ_GHZ, alt.degrees, rain, hum)
                    snr = calculate_snr(fspl, l_atm)
                    
                    # Deterministic micro-variance for space weather tied to UTC timestamp
                    # High-frequency scintillation mimicking K-index variations
                    unix_min = current_time.timestamp() / 60.0
                    f107 = 135.0 + 10.0 * math.sin(unix_min / 1440.0) + 1.5 * math.sin(unix_min)
                    k_index = 2.0 + 1.0 * math.cos(unix_min / 60.0) + 0.5 * math.cos(unix_min / 3.0)
                    
                    records.append({
                        'pass_id': pass_id,
                        'timestamp': current_time,
                        'slant_range_km': distance.km,
                        'elevation_deg': alt.degrees,
                        'rain_rate_mmh': rain,
                        'humidity': hum,
                        'cloud_cover': cloud,
                        'f107_flux': round(f107, 3),
                        'k_index': round(k_index, 3),
                        'fspl_db': fspl,
                        'l_atm_db': l_atm,
                        'snr_db': snr
                    })
                
                current_time += timedelta(minutes=1)

    df = pd.DataFrame(records)
    valid_passes = df['pass_id'].value_counts()[lambda x: x >= 5].index
    df = df[df['pass_id'].isin(valid_passes)]
    
    output_path = os.path.dirname(__file__) + '/historical_training_data.csv'
    df.to_csv(output_path, index=False)
    print(f"Generated {len(df)} historical entries across {len(valid_passes)} passes.")
    return df

if __name__ == "__main__":
    generate_historical_dataset()
