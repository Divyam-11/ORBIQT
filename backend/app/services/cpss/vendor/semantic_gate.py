import torch
import torch.nn as nn
import torch.nn.functional as F

class SemanticGate(nn.Module):
    """
    A lightweight neural network that processes sensor data
    and outputs a Differentiable Binary Decision (Open/Close) 
    using the Gumbel-Softmax estimator.
    """
    def __init__(self, input_dim=517, hidden_dim=64, tau=1.0):
        super(SemanticGate, self).__init__()
        self.tau = tau # Temperature for Gumbel-Softmax
        
        # Simple MLP for the Gate
        self.network = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, 2) # Outputs logits for [Close, Open]
        )

    def forward(self, x, hard=False, noisy=True):
        """
        x: Sensor data tensor (e.g., [batch_size, 1])
        hard: If True, outputs exact 0 or 1. If False, outputs continuous proxy for backprop.
        noisy: If True, use Gumbel-softmax (training). If False, use plain softmax (eval).
               Gumbel noise at eval corrupts gate outputs when logits are weak.
        """
        logits = self.network(x)

        if noisy:
            # Training: Gumbel-softmax for differentiable discrete sampling
            gate_probs = F.gumbel_softmax(logits, tau=self.tau, hard=hard, dim=-1)
        else:
            # Eval: clean softmax — no Gumbel noise to corrupt weak logits
            gate_probs = F.softmax(logits / self.tau, dim=-1)

        # We only care about the "Open" probability (Gate = 1)
        gate_open = gate_probs[:, 1].unsqueeze(1)

        return gate_open, logits
