# OrbiQT Sat-XAI: Design & System Specification

Based strictly on the codebase (`frontend2.0`), `PROJECT_READTHROUGH.md`, and application logic, here are the exact design constraints, visual identity, and product shape that dictate the interface. Nothing has been invented; every detail is sourced from existing code and documentation.

## 1. Product Identity & Copy
**Product Name:** OrbiQT Sat-XAI
**Core Taglines & Headlines:**
- *OrbiQT Live Command: Real-Time Global Tracking & Payload Scheduling*
- *OrbiQT Continuous Simulator: Step-by-step Test Dataset Playback*
- *Autonomous, AI-driven satellite transmission scheduling platform.*

**Terminology (From Frontend & API):**
- **Machine Learning Engine:** XGBoost, Learning-to-Rank (LTR), SHAP (SHapley Additive exPlanations)
- **Metrics:** NDCG (>0.9969), Kendall Tau (~0.9802), Target SNR (dB), Slant Range (km), Rain Rate (mm/h)
- **Data Entities:** Sentinel-1A (LEO, ~700km altitude), XAI Predicted Rank, Optimal Window, Best Transmission Time
- **Payload Types:** Telemetry (1 min), Imagery Dump (3 min), Full SAR Payload (5 min)

## 2. Codebase Purpose & Goals
The core purpose is to guarantee peak transmission scheduling (NDCG >0.99) while providing transparent explanations (via SHAP) to the operator regarding *why* specific transmission windows were chosen, thereby bridging the gap between Blackbox AI and mission-critical space operations.

**Critical Files Defining the System:**
- `data_pipeline.py`: Orbital Physics Simulation, Space Weather, Target SNR.
- `train_xgboost.py` / `main.py`: The XAI Engine & Live Inference endpoints.
- `frontend2.0/src/app/globals.css`: The source of truth for visual tokens and the "Glassmorphic Futurism" aesthetic.
- `frontend2.0/src/app/simulator/page.tsx`: Dictates the live continuous playback and plotting logic.

## 3. Native Shape: A Continuous Timeline & Tracker
The codebase organizes around continuous tracking and time-series data. The application is natively shaped as a **Timeline and Spatial Tracker**.
- **The Dominant Feature:** The README leads with *Orbital Physics Simulation* and *Learning-to-Rank*. The primary interface must prioritize the `GlobeTracker` (Spatial) and the `Signal to Noise vs AI Prediction Curve` (Timeline). 
- **Sliding Continuous Windows:** The core logic evaluates blocks of time. The UI shouldn't be segmented into unrelated cards; it should reflect a continuous timeline of satellite passes and predicted ranks, emphasizing "What matters" (The ranked priority) before "What measures" (raw atmospheric data).

## 4. Visual Identity (From `globals.css`)
The project utilizes a highly specific "Glassmorphic Futurism" design system with deep space hues and vibrant cyan accents.

### Color Tokens
* **Backgrounds:** Deep space slate (`#020617`, `#0c1324`) with radial gradient dot-matrix patterns (`rgba(34, 211, 238, 0.05)`).
* **Primary (Accents & Highlights):** Cyan/Aqua (`--color-primary: #8aebff`, `#22d3ee`).
* **Secondary (Data & XAI Metrics):** Soft Blue (`--color-secondary-fixed: #d8e2ff`).
* **Alert/Warning:** Rose/Red for rain rate/atmospheric interference (`--color-error: #ffb4ab`, `#f43f5e`).
* **Surfaces:** Translucent glass layers (`rgba(12, 19, 36, 0.6)`) with subtle cyan borders (`rgba(34, 211, 238, 0.2)`).

### Typography
* **Display / Headlines / Monospace:** Space Grotesk (`--font-display-xl`, `--font-metrics-num`, `--font-label-mono`). Used for large data readouts, digital clocks, and section headers.
* **Body:** Inter (`--font-body-md`). Used for descriptive text and standard UI elements.

### Component Patterns & Styling
* **Glass Cards (`.glass-card`, `.glass-panel`):** Heavy use of `backdrop-filter: blur(12px)` and transparent surface containers to simulate HUDs.
* **Interactive Elements:** Buttons use glowing hover states (`box-shadow: 0 0 20px rgba(34, 211, 238, 0.3)`) and `.pulse-dot` animations.
* **Data Visualization:** Recharts-based step-after lines (`strokeWidth={3}`) for precise SNR and XGBoost rank mapping over a Cartesian grid.
* **Status Badges:** Metrics like "TRUE PHYSICAL PEAK" and "XAI PRIMARY RECOMMENDATION" use ultra-small, tracked-out typography (`text-[10px] uppercase tracking-widest font-extrabold`).

## 5. UI Structure Translation
1. **Primary Focus:** The `GlobeTracker` dominating the viewport.
2. **Contextual Side-Panel:** A continuous scrolling or sticky pane showing Payload Analytics (Telemetry, Imagery, SAR).
3. **Continuous Simulator:** A massive real-time timeline (LineChart) comparing True SNR vs. XAI Predicted Rank alongside current step-by-step physical telemetry (Slant Range, Rain Rate).
