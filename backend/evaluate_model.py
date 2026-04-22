import pandas as pd
import numpy as np
import xgboost as xgb
from sklearn.model_selection import train_test_split
from sklearn.metrics import ndcg_score
from scipy.stats import kendalltau
import os

def evaluate_model():
    data_path = os.path.join(os.path.dirname(__file__), 'historical_training_data.csv')
    model_path = os.path.join(os.path.dirname(__file__), 'sat_xai_ranker.json')
    report_path = os.path.join(os.path.dirname(__file__), 'evaluation_report.txt')

    if not os.path.exists(data_path) or not os.path.exists(model_path):
        print("Error: Ensure historical dataset and trained model exist before evaluating.")
        return

    print("Loading data and Model...")
    df = pd.read_csv(data_path)
    df = df.sort_values(by=['pass_id', 'timestamp'])
    
    features = ['slant_range_km', 'elevation_deg', 'rain_rate_mmh', 'humidity', 'cloud_cover', 'f107_flux', 'k_index']
    
    df['relevance'] = df.groupby('pass_id')['snr_db'].rank(method='dense').astype(int) - 1
    target = 'relevance'
    
    pass_ids = df['pass_id'].unique()
    # Identical random state ensures we test the exact same split that the model was blind to during training
    train_passes, test_passes = train_test_split(pass_ids, test_size=0.2, random_state=42)
    test_df = df[df['pass_id'].isin(test_passes)].copy()
    
    X_test = test_df[features]
    
    model = xgb.XGBRanker()
    model.load_model(model_path)
    
    print("Computing inference on Test Set...")
    test_df['predicted_rank'] = model.predict(X_test)
    
    ndcg_scores = []
    kendall_scores = []
    
    for pid, group in test_df.groupby('pass_id'):
        if len(group) > 1:
            y_t = np.asarray([group[target].values])
            y_p = np.asarray([group['predicted_rank'].values])
            try:
                n_score = ndcg_score(y_t, y_p)
                ndcg_scores.append(n_score)
                k_score, _ = kendalltau(group[target].values, group['predicted_rank'].values)
                if not np.isnan(k_score):
                    kendall_scores.append(k_score)
            except ValueError:
                pass
                
    avg_ndcg = np.mean(ndcg_scores) if ndcg_scores else 0
    avg_kendall = np.mean(kendall_scores) if kendall_scores else 0
    
    report_text = f"""=======================================
      ORBIQT MODEL EVALUATION REPORT          
=======================================
Dataset Split Details:
- Total Historical Passes  : {len(pass_ids)}
- Training Data Passes     : {len(train_passes)} (80%)
- Blind Test Set Passes    : {len(test_passes)} (20%)

Pairwise Ranking Metrics (Tested strictly on Unseen Data):
- Average NDCG Score      : {avg_ndcg:.4f}  (1.0 is Perfect Ranking)
- Average Kendall Tau     : {avg_kendall:.4f}  (1.0 is Perfect Orderly Sort)

Interpretation:
The NDCG (Normalized Discounted Cumulative Gain) represents how accurately XGBoost ranked the top-tier minutes of SNR without confusing them with high-interference weather minutes.
======================================="""

    print("\n" + report_text + "\n")
    
    with open(report_path, "w") as f:
        f.write(report_text)
        
    print(f"Metrics successfully exported to {report_path}")

if __name__ == "__main__":
    evaluate_model()
