"""
agent_policy.py — SatNet 2.0 Edge AI Agent

Combines the frozen ResNet-18 Vision Backbone with the trainable MLP Semantic Gate.

Data Flow:
  INPUT: Observation Dict { 'image': [B, 3, 64, 64], 'telemetry': [B, 5] }
  PROCESS:
    1. Pass 'image' through FrozenResNetExtractor -> [B, 512]
    2. Concat with 'telemetry' -> [B, 517]
    3. Pass through SemanticGate -> Gate Open Prob [B, 1]
  OUTPUT: Gate action probability
"""

import torch
import torch.nn as nn
from vision_backbone import FrozenResNetExtractor
from semantic_gate import SemanticGate

class EdgeAIPolicy(nn.Module):
    def __init__(self, device=None, tau=1.0):
        super(EdgeAIPolicy, self).__init__()
        
        self.device = device if device else torch.device("cuda" if torch.cuda.is_available() else "cpu")
        
        # Frozen Vision Backbone (Extracts semantic target features)
        self.vision = FrozenResNetExtractor(device=self.device)
        
        # Trainable Gate (Decides: Does VoI justify Energy cost?)
        # 512 vision features + 5 telemetry values (battery, eclipse, gs_visible, angle, buffer) = 517
        self.gate = SemanticGate(input_dim=517, hidden_dim=64, tau=tau)
        self.gate.to(self.device)

    def forward(self, obs_dict, hard=False, noisy=True):
        """
        obs_dict: Contains 'image' [B, 3, H, W] and 'telemetry' [B, 5]
        noisy: If True, use Gumbel-softmax (training). If False, plain softmax (eval).
        """
        images = obs_dict['image']
        telemetry = obs_dict['telemetry']

        # Ensure tensors & device
        if not isinstance(telemetry, torch.Tensor):
            telemetry = torch.tensor(telemetry, dtype=torch.float32)
        telemetry = telemetry.to(self.device)

        # 1. Vision Feature Extraction
        vision_features = self.vision(images)  # [B, 512]

        # 2. Concatenate State
        combined_state = torch.cat([vision_features, telemetry], dim=1)  # [B, 517]

        # 3. Gate Decision
        gate_open, logits = self.gate(combined_state, hard=hard, noisy=noisy)

        return gate_open, logits, combined_state


# ─── Visual Step Verification ──────────────────────────────────────────────────
if __name__ == "__main__":
    import numpy as np
    print("\n[Visual Step] Initializing EdgeAIPolicy (Vision + Gate)...")
    policy = EdgeAIPolicy()
    
    # Simulate an observation block (Batch Size = 1)
    # EuroSAT image [1, 3, 64, 64]
    dummy_image = torch.rand(1, 3, 64, 64)
    # Telemetry: Battery=80%, Eclipse=0(Sun), GS_Visible=1, Angle=45 deg, Buffer=0
    dummy_telem = torch.tensor([[0.8, 0.0, 1.0, 45.0/360.0, 0.0]])
    
    obs = {'image': dummy_image, 'telemetry': dummy_telem}
    
    print("\n[Visual Step] Passing observation through policy...")
    gate_open, logits, state = policy(obs, hard=True)
    
    print(f"  -> State Vector Shape: {state.shape} (512 vision + 5 telemetry)")
    print(f"  -> Logits [Close, Open]: {logits.detach().cpu().numpy()[0]}")
    print(f"  -> Final Gate Decision (Hard=True): {gate_open.item()}")
    
    print("\n✅ Phase B components successfully integrated!")
