import os
import json
import asyncio
import xgboost as xgb
import shap
import pandas as pd
import numpy as np
import time
import requests
import math
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from datetime import datetime, timedelta, timezone
from skyfield.api import Topos, load, EarthSatellite
import random
from sklearn.model_selection import train_test_split
from dotenv import load_dotenv
import google.generativeai as genai
from contextlib import asynccontextmanager
from pydantic import BaseModel, Field
from data_pipeline import calculate_fspl, calculate_atmospheric_attenuation, calculate_snr

load_dotenv()
if os.getenv("GEMINI_API_KEY"):
    genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
    llm_model = genai.GenerativeModel('gemini-2.5-flash')
else:
    llm_model = None

# Phase 1: Parameterize Ground Stations & RF Links
class LinkBudgetConfig(BaseModel):
    lat: float = Field(default=30.3398)
    lon: float = Field(default=76.3869)
    elevation_m: float = Field(default=250.0)
    freq_ghz: float = Field(default=12.0)
    eirp_dbw: float = Field(default=50.0)
    g_t_dbk: float = Field(default=15.0)
    satellite_name: str = Field(default="SENTINEL-1A")

# Phase 2: High-Speed In-Memory TLE Caching
tle_cache = {}
ts = load.timescale()

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Loading TLEs into high-speed in-memory cache...")
    try:
        satellites = load.tle_file('https://celestrak.org/NORAD/elements/gp.php?GROUP=active&FORMAT=tle')
        for sat in satellites:
            tle_cache[sat.name.strip()] = sat
        print(f"Loaded {len(tle_cache)} satellites into cache.")
    except Exception as e:
        print(f"Failed to load TLEs: {e}")
    yield
    tle_cache.clear()

app = FastAPI(title="OrbiQT Sat-XAI Engine", lifespan=lifespan)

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

def get_live_forecast_interpolated(lat: float, lon: float):
    url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&hourly=rain,relative_humidity_2m,cloud_cover&forecast_days=2"
    try:
        res = requests.get(url, timeout=5)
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

def fetch_live_space_weather():
    # Phase 3: Replace Mock Synthetic Space Weather with Live Ingestion
    f107 = 135.0
    k_index = 2.0
    try:
        res = requests.get("https://services.swpc.noaa.gov/json/planetary-k-index-1-minute.json", timeout=5)
        if res.status_code == 200:
            data = res.json()
            if len(data) > 0:
                k_index = float(data[-1]['kp_index'])
    except Exception as e:
        print(f"Failed to fetch live K-index, using nominal fallback. {e}")
        
    return f107, k_index

@app.post("/live-orbit")
def live_orbit(config: LinkBudgetConfig):
    """Returns 3D Globe subpoints for current location and 90 min trajectory."""
    satellite = tle_cache.get(config.satellite_name.strip())
    if not satellite and len(tle_cache) > 0:
        satellite = next(iter(tle_cache.values()))
        
    now = datetime.now(timezone.utc)
    t_now = ts.utc(now.year, now.month, now.day, now.hour, now.minute, now.second)
    subpoint = satellite.at(t_now).subpoint()
    
    ground_station = Topos(latitude_degrees=config.lat, longitude_degrees=config.lon, elevation_m=config.elevation_m)
    topocentric = (satellite - ground_station).at(t_now)
    alt, az, distance = topocentric.altaz()
    
    # Calculate simple fake SNR / attenuation for visual dashboard sync (or real if available)
    # Simple free space path loss math logic for demo
    freq_hz = config.freq_ghz * 1e9
    lam = 299792458 / freq_hz
    fspl = 20 * math.log10(distance.m) + 20 * math.log10(freq_hz) - 147.55
    snr_db = config.eirp_dbw + config.g_t_dbk - fspl + 228.6
    rain_atten = max(0, 15 - (alt.degrees * 0.1)) if alt.degrees > 0 else 0
    
    current_pos = {
        "lat": subpoint.latitude.degrees,
        "lng": subpoint.longitude.degrees,
        "alt": subpoint.elevation.km,
        "slant_range_km": distance.km,
        "elevation_deg": alt.degrees,
        "snr_db": snr_db,
        "rain_atten": rain_atten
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
        "satellite": config.satellite_name,
        "current_position": current_pos,
        "trajectory": trajectory
    }


@app.get("/live-orbit/stream")
async def live_orbit_stream(request: Request, config: LinkBudgetConfig = Depends()):
    """Push live orbit fixes over SSE with resumable event ids and heartbeats."""
    last_event_id = request.headers.get("last-event-id", "0")
    try:
        sequence = max(0, int(last_event_id))
    except ValueError:
        sequence = 0

    async def event_generator():
        nonlocal sequence
        yield "retry: 2000\n\n"
        while True:
            if await request.is_disconnected():
                break

            try:
                # The existing orbit calculation is synchronous; keep it off
                # the event loop so one slow TLE calculation cannot block the
                # rest of the API.
                payload = await asyncio.to_thread(live_orbit, config)
                sequence += 1
                envelope = {
                    "sequence": sequence,
                    "server_timestamp": datetime.now(timezone.utc).isoformat(),
                    "data": payload,
                }
                yield f"id: {sequence}\nevent: orbit\ndata: {json.dumps(envelope, separators=(',', ':'))}\n\n"
            except Exception as error:
                # Keep the stream alive for transient calculation failures;
                # the next cycle can recover without a full browser reconnect.
                error_payload = {"message": str(error), "server_timestamp": datetime.now(timezone.utc).isoformat()}
                yield f"event: orbit-error\ndata: {json.dumps(error_payload, separators=(',', ':'))}\n\n"

            await asyncio.sleep(5)
            # SSE comments are invisible to the UI but keep proxies and the
            # browser connection alive between orbit fixes.
            yield ": heartbeat\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

def fetch_live_api_pass(config: LinkBudgetConfig):
    satellite = tle_cache.get(config.satellite_name.strip())
    if not satellite and len(tle_cache) > 0:
        satellite = next(iter(tle_cache.values()))
        
    ground_station = Topos(latitude_degrees=config.lat, longitude_degrees=config.lon, elevation_m=config.elevation_m)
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

    weather_df = get_live_forecast_interpolated(config.lat, config.lon)
    f107_live, k_index_live = fetch_live_space_weather()
    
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
            
        # Calculate subpoint
        subpoint = satellite.at(sky_t).subpoint()
        
        if distance.km > 0 and alt.degrees > 0:
            fspl = calculate_fspl(distance.km, config.freq_ghz)
            l_atm = calculate_atmospheric_attenuation(config.lat, config.lon, config.freq_ghz, alt.degrees, rain, hum)
            snr = calculate_snr(fspl, l_atm, config)
        else:
            snr = 0.0
        
        records.append({
            'timestamp': current_time.isoformat(),
            'minute_offset': minute_offset,
            'slant_range_km': distance.km,
            'elevation_deg': alt.degrees,
            'rain_rate_mmh': rain,
            'humidity': hum,
            'cloud_cover': cloud,
            'f107_flux': f107_live,
            'k_index': k_index_live,
            'snr_db': snr,
            'sat_lat': subpoint.latitude.degrees,
            'sat_lon': subpoint.longitude.degrees
        })
        current_time += timedelta(minutes=1)
        minute_offset += 1
        
    df = pd.DataFrame(records)
    
    # Phase 4: Dynamic Interactive Feature Engine
    # Calculate interactions over runtime data matrix
    df['rain_rate_delta'] = df['rain_rate_mmh'].diff().fillna(0)
    df['elevation_vs_range'] = df['elevation_deg'] / (df['slant_range_km'] + 1e-6)
    
    return df

@app.post("/simulate-pass")
def simulate_pass(config: LinkBudgetConfig):
    if not explainer:
        return {"error": "Model not loaded. Train the AI model first."}
        
    start_cpu_time = time.time()
    
    try:
        df = fetch_live_api_pass(config)
    except Exception as e:
        return {"error": str(e)}
        
    # Strictly extract only the model's required 7 features
    # This prevents pandas metadata or unexpected shapes from breaking SHAP
    X_live = df[FEATURES]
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
            Here are the feature contributions:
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
    
    # ensure is_best_predicted property is present for frontend compatibility
    df['is_best_predicted'] = False
    df.loc[bti_idx, 'is_best_predicted'] = True
    
    end_cpu_time = time.time()
    latency_ms = (end_cpu_time - start_cpu_time) * 1000
    
    return {
        "pass_id": f"LIVE_{config.satellite_name}_{df.iloc[0]['timestamp']}",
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

@app.get("/satellites")
def get_satellites():
    if not tle_cache:
        return {"satellites": ["SENTINEL-1A", "ISS (ZARYA)"]}
    return {"satellites": list(tle_cache.keys())} # Return all satellites for frontend filtering

@app.post("/simulate-test-pass")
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
