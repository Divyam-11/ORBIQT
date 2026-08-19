"""
vision_backbone.py — Edge AI Semantic Extractor for SatNet 2.0

Design Decision (from implementation_plan.md, Decision 4):
  - ResNet-18 is used instead of ViT-B/16 for 64x64 EuroSAT tiles because it is
    significantly lighter (11M vs 86M params) and runs fast on CPU, while still
    providing rich semantic features (512-D embedding).
  - The backbone is FROZEN. The satellite RL agent only trains its tiny MLP Gate.

Data Flow:
  INPUT:  Raw image tensor [B, 3, 64, 64]
  PROCESS: Pass through frozen ResNet-18 (up to avgpool)
  OUTPUT: 512-D semantic feature embedding [B, 512]
"""

import torch
import torch.nn as nn
import torchvision.models as models

class FrozenResNetExtractor(nn.Module):
    def __init__(self, device=None):
        super(FrozenResNetExtractor, self).__init__()
        
        if device is None:
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        else:
            self.device = device
            
        print(f"[Vision Backbone] Loading ResNet-18 on {self.device}...")
        
        # Load pre-trained ResNet-18
        # Using default weights (ImageNet) which transfer well to satellite imagery
        resnet = models.resnet18(weights=models.ResNet18_Weights.DEFAULT)
        
        # Remove the final fully connected layer to just get the 512-D features
        modules = list(resnet.children())[:-1]
        self.feature_extractor = nn.Sequential(*modules)
        
        # Freeze all layers (satellite agent doesn't train the massive vision model,
        # it only trains the lightweight gate on top of it)
        for param in self.feature_extractor.parameters():
            param.requires_grad = False
            
        self.feature_extractor.to(self.device)
        self.feature_extractor.eval() # Always in eval mode (batch norm, dropout fixed)
        
    def forward(self, x):
        """
        x: [B, 3, H, W] tensor of images
        returns: [B, 512] feature vector
        """
        # Ensure correct device and type
        if not isinstance(x, torch.Tensor):
            x = torch.tensor(x, dtype=torch.float32)
        x = x.to(self.device)
        
        # ResNet expects normalized inputs (ImageNet stats)
        # EuroSAT loader provides [0, 1] normalized tensors.
        # We apply ImageNet normalization here so the pre-trained weights work optimally.
        mean = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1).to(self.device)
        std = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1).to(self.device)
        x = (x - mean) / std
        
        with torch.no_grad(): # Double protection against gradient tracking
            features = self.feature_extractor(x)
            
        # features is [B, 512, 1, 1] after avgpool. Flatten to [B, 512]
        return features.view(features.size(0), -1)

# ─── Quick Verification ──────────────────────────────────────────────────
if __name__ == "__main__":
    extractor = FrozenResNetExtractor()
    
    # Simulate a batch of 2 EuroSAT tiles (3 channels, 64x64)
    dummy_images = torch.rand(2, 3, 64, 64)
    
    features = extractor(dummy_images)
    print(f"Input shape:  {dummy_images.shape}")
    print(f"Output shape: {features.shape}  (Expected: [2, 512])")
    print(f"Requires grad: {features.requires_grad} (Expected: False)")
