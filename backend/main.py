import os
import json
import xgboost as xgb
import shap
import pandas as pd
import numpy as np
import time
import requests
import math
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from datetime import datetime, timedelta, timezone
from skyfield.api import Topos, load, EarthSatellite
import random
from sklearn.model_selection import train_test_split
from dotenv import load_dotenv
import google.generativeai as genai

load_dotenv()
if os.getenv("GEMINI_API_KEY"):
    genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
    llm_model = genai.GenerativeModel('gemini-2.5-flash')
else:
    llm_model = None

app = FastAPI(title="OrbiQT Sat-XAI Engine")

# Setup CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

model_path = os.path.join(os.path.dirname(__file__), 'sat_xai_ranker.json')
ranker = xgb.XGBRanker()
explainer = None

if os.path.exists(model_path):
    ranker.load_model(model_path)
    explainer = shap.TreeExplainer(ranker)

FEATURES = ['slant_range_km', 'elevation_deg', 'rain_rate_mmh', 'humidity', 'cloud_cover', 'f107_flux', 'k_index']
PATIALA_LAT = 30.3398
PATIALA_LON = 76.3869
ELEVATION_M = 250.0 

def get_live_forecast_interpolated():
    url = f"https://api.open-meteo.com/v1/forecast?latitude={PATIALA_LAT}&longitude={PATIALA_LON}&hourly=rain,relative_humidity_2m,cloud_cover&forecast_days=2"
    try:
        res = requests.get(url)
        data = res.json()
        df = pd.DataFrame({
            'time': pd.to_datetime(data['hourly']['time']),
            'rain_rate': data['hourly']['rain'],
            'humidity': data['hourly']['relative_humidity_2m'],
            'cloud_cover': data['hourly']['cloud_cover']
        })
        df.set_index('time', inplace=True)
        return df.resample('1min').interpolate(method='linear')
    except Exception as e:
        return pd.DataFrame()

@app.get("/live-orbit")
def live_orbit():
    """Returns 3D Globe subpoints for current location and 90 min trajectory."""
    ts = load.timescale()
    satellites = load.tle_file('https://celestrak.org/NORAD/elements/gp.php?GROUP=active&FORMAT=tle')
    by_name = {sat.name: sat for sat in satellites}
    satellite = by_name.get('SENTINEL-1A')
    if not satellite:
        satellite = satellites[0]
        
    now = datetime.now(timezone.utc)
    t_now = ts.utc(now.year, now.month, now.day, now.hour, now.minute, now.second)
    subpoint = satellite.at(t_now).subpoint()
    
    current_pos = {
        "lat": subpoint.latitude.degrees,
        "lng": subpoint.longitude.degrees,
        "alt": subpoint.elevation.km
    }
    
    trajectory = []
    # Project next 90 minutes
    for i in range(90):
        f_time = now + timedelta(minutes=i)
        t_f = ts.utc(f_time.year, f_time.month, f_time.day, f_time.hour, f_time.minute)
        sub = satellite.at(t_f).subpoint()
        trajectory.append({
            "lat": float(sub.latitude.degrees),
            "lng": float(sub.longitude.degrees),
            "alt": float(sub.elevation.km)
        })
        
    return {
        "satellite": "SENTINEL-1A",
        "current_position": current_pos,
        "trajectory": trajectory
    }

def fetch_live_api_pass():
    ts = load.timescale()
    satellites = load.tle_file('https://celestrak.org/NORAD/elements/gp.php?GROUP=active&FORMAT=tle')
    by_name = {sat.name: sat for sat in satellites}
    satellite = by_name.get('SENTINEL-1A')
    if not satellite:
        satellite = satellites[0]
        
    ground_station = Topos(latitude_degrees=PATIALA_LAT, longitude_degrees=PATIALA_LON, elevation_m=ELEVATION_M)
    now = datetime.now(timezone.utc)
    t0 = ts.utc(now.year, now.month, now.day, now.hour, now.minute)
    t1 = ts.utc(now.year, now.month, now.day + 2) 
    
    t, events = satellite.find_events(ground_station, t0, t1, altitude_degrees=10.0)
    
    pass_start, pass_end = None, None
    for ti, event in zip(t, events):
        if event == 0:
            pass_start = ti
        elif event == 2 and pass_start is not None:
            pass_end = ti
            break
            
    if pass_start is None or pass_end is None:
        raise ValueError("Could not find an upcoming pass.")

    weather_df = get_live_forecast_interpolated()
    records = []
    current_time = pass_start.utc_datetime().replace(second=0, microsecond=0)
    end_time = pass_end.utc_datetime()
    
    minute_offset = 0
    while current_time <= end_time:
        sky_t = ts.utc(current_time.year, current_time.month, current_time.day, 
                      current_time.hour, current_time.minute, current_time.second)
        topocentric = (satellite - ground_station).at(sky_t)
        alt, az, distance = topocentric.altaz()
        
        try:
            if not weather_df.empty:
                w = weather_df.loc[current_time.replace(tzinfo=None)]
                rain = float(w['rain_rate'])
                hum = float(w['humidity'])
                cloud = float(w['cloud_cover'])
            else:
                rain, hum, cloud = 0.0, 50.0, 0.0
        except KeyError:
            rain, hum, cloud = 0.0, 50.0, 0.0
            
        unix_min = current_time.timestamp() / 60.0
        f107 = 135.0 + 10.0 * math.sin(unix_min / 1440.0) + 1.5 * math.sin(unix_min)
        k_index = 2.0 + 1.0 * math.cos(unix_min / 60.0) + 0.5 * math.cos(unix_min / 3.0)
        
        records.append({
            'timestamp': current_time.isoformat(),
            'minute_offset': minute_offset,
            'slant_range_km': distance.km,
            'elevation_deg': alt.degrees,
            'rain_rate_mmh': rain,
            'humidity': hum,
            'cloud_cover': cloud,
            'f107_flux': round(f107, 3),
            'k_index': round(k_index, 3),
        })
        current_time += timedelta(minutes=1)
        minute_offset += 1
        
    return pd.DataFrame(records)

@app.get("/simulate-pass")
def simulate_pass():
    if not explainer:
        return {"error": "Model not loaded. Train the AI model first."}
        
    start_cpu_time = time.time()
    
    try:
        df = fetch_live_api_pass()
    except Exception as e:
        return {"error": str(e)}
        
    X_live = df[FEATURES]
    # Strip pandas formatting (.values) and explicitly force the feature names
    dmatrix_live = xgb.DMatrix(X_live.values, feature_names=FEATURES)
    scores = ranker.get_booster().predict(dmatrix_live)
    df['rank_score'] = scores
    
    # Payload Sizes: Calculate Contiguous Sliding Windows
    windows = {}
    for size, name in [(1, 'telemetry_1min'), (3, 'imagery_3min'), (5, 'sar_5min')]:
        if len(df) >= size:
            rolling = df['rank_score'].rolling(window=size).sum()
            best_end_idx = rolling.idxmax()
            best_start_idx = int(best_end_idx - size + 1)
            start_min = df.iloc[best_start_idx]
            windows[name] = {
                "start_minute_offset": int(start_min['minute_offset']),
                "start_timestamp": start_min['timestamp'],
                "duration_mins": size,
                "window_score": round(float(rolling.max()), 3)
            }
        else:
            windows[name] = {"error": "Pass too short for this payload size"}
    
    # Keep the #1 best individual minute for SHAP backwards compatibility
    bti_idx = int(np.argmax(scores))
    top_minute = df.iloc[bti_idx]
    
    X_bti = X_live.iloc[[bti_idx]]
    shap_values = explainer(X_bti)
    
    base_value = float(shap_values.base_values[0])
    contributions = []
    
    for j, feature in enumerate(FEATURES):
        contributions.append({
            "name": feature,
            "actual_value": round(float(X_bti.iloc[0][feature]), 2),
            "contribution": float(shap_values.values[0][j])
        })
    
    shap_receipt = {
        "base_value": round(base_value, 4),
        "additive_contributions": contributions
    }
    
    if llm_model:
        try:
            prompt = f"""
            You are an AI Explainability expert. The model just predicted the signal quality (rank score) for a satellite pass at a specific minute. 
            The base value of the model is {base_value:.4f}. 
            The final score depends on the additive contributions of various features.
            Here are the feature contributions (positive means it increased the score, negative means it decreased it):
            {json.dumps(contributions, indent=2)}
            
            Explain why the model made this prediction. Provide a detailed, pointwise breakdown in Markdown format.
            You MUST use exactly this format:
            
            **Summary**: A short introductory sentence summarizing the overall prediction confidence.
            
            **Positive Factors**:
            * [First positive factor detail]
            * [Second positive factor detail]
            
            **Negative Factors**:
            * [First negative factor detail]
            * [Second negative factor detail]
            
            **Conclusion**: A concluding sentence on what this means for the transmission window.
            """
            response = llm_model.generate_content(prompt)
            shap_receipt["llm_explanation"] = response.text
        except Exception as e:
            shap_receipt["llm_explanation"] = f"Explanation generation failed: {str(e)}"
    
    end_cpu_time = time.time()
    latency_ms = (end_cpu_time - start_cpu_time) * 1000
    
    return {
        "pass_id": f"LIVE_SENTINEL-1A_{df.iloc[0]['timestamp']}",
        "latency_ms": round(latency_ms, 2),
        "best_time_instance": {
            "minute_offset": int(top_minute['minute_offset']),
            "timestamp": top_minute['timestamp'],
            "rank_score": float(top_minute['rank_score'])
        },
        "payload_windows": windows,
        "pass_data": df.to_dict(orient="records"),
        "shap_receipt": shap_receipt
    }

@app.get("/simulate-test-pass")
def get_simulate_test_pass(pass_id: str = None):
    data_path = os.path.join(os.path.dirname(__file__), 'historical_training_data.csv')
    if not os.path.exists(data_path):
        return {"error": "Training data not found. Run data pipeline first."}
        
    df = pd.read_csv(data_path)
    df = df.sort_values(by=['pass_id', 'timestamp'])
    
    pass_ids = df['pass_id'].unique()
    train_passes, test_passes = train_test_split(pass_ids, test_size=0.2, random_state=42)
    
    target_pass_id = int(pass_id) if pass_id and pass_id.isdigit() else int(random.choice(test_passes))
    pass_df = df[df['pass_id'] == target_pass_id].copy()
    
    if pass_df.empty:
        return {"error": "Pass ID not found in dataset."}
        
    if ranker and hasattr(ranker, "predict"):
        # Strip pandas formatting (.values) and explicitly force the feature names
        dmatrix_test = xgb.DMatrix(pass_df[FEATURES].values, feature_names=FEATURES)
        scores = ranker.get_booster().predict(dmatrix_test)
        pass_df['predicted_rank'] = scores
    else:
        pass_df['predicted_rank'] = 0
        
    best_actual_idx = pass_df['snr_db'].idxmax()
    best_actual_ts = pass_df.loc[best_actual_idx, 'timestamp']
    
    if ranker and hasattr(ranker, "predict"):
        best_pred_idx = pass_df['predicted_rank'].idxmax()
        best_pred_ts = pass_df.loc[best_pred_idx, 'timestamp']
    else:
        best_pred_ts = None
        
    records = pass_df.to_dict(orient='records')
    for r in records:
        r['is_best_actual'] = (r['timestamp'] == best_actual_ts)
        r['is_best_predicted'] = (r['timestamp'] == best_pred_ts)
        
    return {
        "pass_id": target_pass_id,
        "is_test_set": target_pass_id in test_passes,
        "records": records
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
