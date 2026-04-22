import pandas as pd
import numpy as np
import xgboost as xgb
from sklearn.model_selection import train_test_split
from sklearn.metrics import ndcg_score
from scipy.stats import kendalltau
import os

def train_ranker():
    data_path = os.path.join(os.path.dirname(__file__), 'historical_training_data.csv')
    if not os.path.exists(data_path):
        print(f"Error: {data_path} not found. Run data_pipeline.py first.")
        return

    df = pd.read_csv(data_path)
    
    df = df.sort_values(by=['pass_id', 'timestamp'])
    
    features = ['slant_range_km', 'elevation_deg', 'rain_rate_mmh', 'humidity', 'cloud_cover', 'f107_flux', 'k_index']
    
    # XGBoost 'rank:pairwise' requires non-negative integer targets for relevance. 
    df['relevance'] = df.groupby('pass_id')['snr_db'].rank(method='dense').astype(int) - 1
    target = 'relevance'
    
    pass_ids = df['pass_id'].unique()
    train_passes, test_passes = train_test_split(pass_ids, test_size=0.2, random_state=42)
    
    train_df = df[df['pass_id'].isin(train_passes)]
    test_df = df[df['pass_id'].isin(test_passes)]
    
    X_train = train_df[features]
    y_train = train_df[target]
    groups_train = train_df.groupby('pass_id').size().values
    
    X_test = test_df[features]
    y_test = test_df[target]
    groups_test = test_df.groupby('pass_id').size().values
    
    print(f"Training on {len(train_passes)} passes, evaluating on {len(test_passes)} passes.")
    
    model = xgb.XGBRanker(
        tree_method='hist',
        objective='rank:pairwise',
        learning_rate=0.1,
        max_depth=5,
        n_estimators=150,
        early_stopping_rounds=10
    )
    
    model.fit(
        X_train, y_train, group=groups_train,
        eval_set=[(X_test, y_test)], eval_group=[groups_test],
        verbose=0 # Suppressing verbose per-epoch logs for clarity
    )
    
    model_path = os.path.join(os.path.dirname(__file__), 'sat_xai_ranker.json')
    model.save_model(model_path)
    
    # ----------------------------------------
    # Advanced Evaluation Metrics
    # ----------------------------------------
    print("Evaluating Test Set Metrics...")
    test_df = test_df.copy()
    test_df['predicted_rank'] = model.predict(X_test)
    
    ndcg_scores = []
    kendall_scores = []
    
    for pid, group in test_df.groupby('pass_id'):
        if len(group) > 1:
            y_t = np.asarray([group[target].values])
            y_p = np.asarray([group['predicted_rank'].values])
            try:
                # Calculate Normalized Discounted Cumulative Gain
                n_score = ndcg_score(y_t, y_p)
                ndcg_scores.append(n_score)
                # Calculate Kendall Rank Correlation Coefficient
                k_score, _ = kendalltau(group[target].values, group['predicted_rank'].values)
                if not np.isnan(k_score):
                    kendall_scores.append(k_score)
            except ValueError:
                pass
                
    avg_ndcg = np.mean(ndcg_scores) if ndcg_scores else 0
    avg_kendall = np.mean(kendall_scores) if kendall_scores else 0
    
    print("\n=======================================")
    print("      Model Evaluation Report          ")
    print("=======================================")
    print(f"Test Pass IDs Evaluated : {len(test_passes)}")
    print(f"Average NDCG Score      : {avg_ndcg:.4f} (1.0 is Perfect)")
    print(f"Average Kendall Tau     : {avg_kendall:.4f} (1.0 is Perfect Order)")
    print("=======================================\n")
    print(f"Model successfully saved to {model_path}")

if __name__ == "__main__":
    train_ranker()
