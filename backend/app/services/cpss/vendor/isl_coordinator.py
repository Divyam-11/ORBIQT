"""
isl_coordinator.py — Hybrid ISL Message-Passing and Leadership Election

Design Decision (from implementation_plan.md, Decision 10):
  - Uses a learned Attention mechanism to evaluate ISL broadcast messages 
    from neighboring satellites.
  - Generates a "leadership score" based on the agent's own state vs neighbors.
  - The satellite with the highest score in the local graph "wins" the right
    to transmit the heavy payload, averting redundant ground station downlinks.

Data Flow:
  INPUT: 
    - my_message: [B, 5] (battery_norm, conf_score, elev_norm, x_norm, y_norm)
    - neighbor_messages: [B, N, 5] list of messages from N neighbors in range
  PROCESS:
    - Queries = W_q * my_message
    - Keys = W_k * [my_message, neighbor_messages]
    - Attention = Softmax(Queries * Keys^T)
  OUTPUT: 
    - am_i_leader: bool (True if my message scored highest)
    - local_scores: raw probabilities for RL training backprop
"""

import torch
import torch.nn as nn
import torch.nn.functional as F

class ISLCoordinator(nn.Module):
    def __init__(self, message_dim=5, hidden_dim=32):
        super(ISLCoordinator, self).__init__()
        
        # W_q: Projects my state into a query
        self.query_proj = nn.Linear(message_dim, hidden_dim)
        
        # W_k: Projects any state (mine or neighbors) into a key
        self.key_proj = nn.Linear(message_dim, hidden_dim)
        
        # Temperature to scale dot-products
        self.scale = hidden_dim ** -0.5

    def forward(self, my_message, neighbor_messages, hard=False):
        """
        my_message: [B, message_dim] -> The local agent's broadcast payload
        neighbor_messages: [B, N, message_dim] -> Received payloads from N neighbors
        hard: If True, returns extremely sharp boolean-like proxy [B, 1]
        
        Returns:
            is_leader: [B, 1] probability (or boolean if hard=True)
            attn_weights: [B, 1+N] distribution of leadership scores
        """
        B = my_message.size(0)
        
        # Append my own message to the pool of messages to evaluate
        # pool shape: [B, 1 + N, message_dim]
        if neighbor_messages is not None and neighbor_messages.size(1) > 0:
            pool = torch.cat([my_message.unsqueeze(1), neighbor_messages], dim=1)
        else:
            pool = my_message.unsqueeze(1) # I am the only one around
            
        N_total = pool.size(1)
            
        # 1. Compute Query (from my perspective)
        q = self.query_proj(my_message).unsqueeze(1) # [B, 1, hidden_dim]
        
        # 2. Compute Keys (from everyone in the pool)
        k = self.key_proj(pool) # [B, N_total, hidden_dim]
        
        # 3. Attention scores: Who deserves to lead? (dot product)
        # We want the network to learn that High Battery + High Target Confidence = Highest Score
        scores = torch.bmm(q, k.transpose(1, 2)) * self.scale # [B, 1, N_total]
        scores = scores.squeeze(1) # [B, N_total]
        
        # Softmax gives a probability distribution summing to 1.0
        attn_weights = F.softmax(scores, dim=-1)
        
        # Note: We placed our own message at index 0. 
        # So attn_weights[:, 0] is the probability that *we* should be the leader.
        my_score = attn_weights[:, 0]
        
        if hard:
            # During execution: Did I score strictly highest?
            max_idx = torch.argmax(attn_weights, dim=-1) # [B]
            is_leader = (max_idx == 0).float() # 1.0 if index 0 won, else 0.0
            
            # Straight-through estimator: keep gradients flowing to my_score
            is_leader = (is_leader - my_score).detach() + my_score
        else:
            # During training: use the soft probability
            is_leader = my_score
            
        return is_leader.unsqueeze(-1), attn_weights


# ─── Visual Step Verification ──────────────────────────────────────────────────
if __name__ == "__main__":
    print("\n[Visual Step] Initializing ISL Attention Coordinator...")
    coordinator = ISLCoordinator(message_dim=5, hidden_dim=32)
    
    # Message format: [Battery_Norm, Target_Conf, Elev_Norm, X_Norm, Y_Norm]
    
    # Scenario: Agent 0 (Bad Battery), Agent 1 (Good Battery), same target area
    # Batch size = 1
    my_msg = torch.tensor([[0.2, 0.9, 0.8, 0.5, 0.5]])       # 20% battery, high confidence, high elevation
    neighbor_msg = torch.tensor([[[0.9, 0.9, 0.8, 0.51, 0.49]]]) # 90% battery, high confidence, high elevation
    
    is_leader, weights = coordinator(my_msg, neighbor_msg, hard=True)
    
    print("\n[Scenario] We have 20% battery, neighbor has 90% battery. Who transmits?")
    print(f"  -> My Message Vector:       {my_msg[0].numpy()}")
    print(f"  -> Neighbor Message Vector: {neighbor_msg[0,0].numpy()}")
    
    # Untrained network will give roughly 50/50. 
    # But during training, it will learn to skew toward the higher battery.
    scores = weights[0].detach().numpy()
    print(f"\n[Untrained Network Outputs]")
    print(f"  -> My Leadership Score (Index 0):       {scores[0]:.4f}")
    print(f"  -> Neighbor Leadership Score (Index 1): {scores[1]:.4f}")
    print(f"  -> (Hard Output) Am I the leader?       {bool(is_leader.item())}")
    
    print("\n✅ ISL Coordinator architecture successfully built!")
