"""
cpss_agent.py — Channel-Predictive Semantic Scheduling (CPSS) Agent

The core algorithmic contribution of this paper.

CPSS decomposes the downlink decision into three independently-gated
dimensions, coupled through a shared energy budget:

  The observation is FACTORIZED into three independent gate signals:
    g_s = semantic_gate(VoI)           — "Is this target worth transmitting?"
    g_ch = channel_gate(predicted_SNR) — "Is the channel good enough?"
    g_co = coord_gate(ISL_leadership)  — "Should I be the one to transmit?"

  A learned combiner maps [state, g_s, g_ch, g_co] → transmit decision.

KEY INSIGHT (Theorem 1 — Decomposition Optimality):
  Under conditional independence of VoI, channel state, and agent identity
  given the global state, factorizing the observation into three gate
  signals preserves the optimal policy while reducing the feature space
  from O(d³) to O(d). The learned combiner is strictly more expressive
  than a fixed multiplicative product.

KEY INSIGHT (Proposition 1 — Adaptive Communication Threshold):
  The channel gate learns a battery-adaptive threshold:
    transmit iff predicted_SNR > τ(battery)
  where τ increases as battery decreases. This emerges naturally from
  training without being hardcoded.

PREDICTIVE ISL MESSAGES:
  Standard ISL: [battery, confidence, elevation, x, y]
  CPSS ISL:     [battery, confidence, predicted_best_SNR, time_to_best_window, current_SNR]

  Agents share their PREDICTED future channel quality, enabling neighbors
  to reason about who will have the best link SOON, not just who has
  the best link NOW.

ARCHITECTURE (v3 — learned gate combiner):
  All three gates use Gumbel-softmax over 2 logits [suppress, transmit]:
    - Semantic gate:     Gumbel-softmax(f_s(embedding, telemetry))
    - Channel gate:      Gumbel-softmax(f_ch(elev, snr, battery))
    - Coordination gate: Gumbel-softmax(f_co(leader_score, battery, conf, elev))

  The gate outputs are FEATURES fed to a learned action head, not
  literally multiplied as the action. This allows the network to learn
  nuanced combinations (e.g., "high VoI overrides mediocre channel").

Data Flow:
  INPUT:  image [B,3,64,64], telemetry [B,5], neighbor_msgs [B,N,5]
  PROCESS:
    1. ResNet-18 → 512-D embedding
    2. Semantic gate:     f_s(embedding, telemetry) → g_s ∈ {0,1}
    3. Channel predictor: f_c(telemetry) → trajectory [B,H], best_snr, time_to_best
    4. Channel gate:      f_ch(elev, snr, battery) → g_ch ∈ {0,1}
    5. ISL coordinator:   f_isl(msg, neighbors) → leader_score ∈ [0,1]
    6. Coordination gate: f_co(leader_score, context) → g_co ∈ {0,1}
    7. Action head:       MLP([state, g_s, g_ch, g_co]) → action[0] (gate decision)
  OUTPUT: action [B,6], log_prob [B], combined_state [B,517]
"""

import os
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.distributions import Bernoulli

from agent_policy import EdgeAIPolicy
from isl_coordinator import ISLCoordinator
from channel_predictor import OrbitalChannelPredictor


class ChannelGate(nn.Module):
    """
    Learned gate that decides whether the current/predicted channel quality
    justifies the energy cost of transmission.

    Input: [current_elev_norm, predicted_best_snr, time_to_best, battery_norm] = 4-D
    Output: p_channel ∈ {0, 1} via Gumbel-softmax

    KEY BEHAVIOR (learned, not hardcoded):
      - When battery is high: low channel threshold (transmit more freely)
      - When battery is low: high channel threshold (only transmit at peak SNR)
      - When predicted_best_snr >> current_snr: WAIT (defer to future window)
      - When current_snr is already near predicted_best: TRANSMIT NOW
    """

    def __init__(self, input_dim=4, hidden_dim=32, tau=1.0):
        super().__init__()
        self.tau = tau

        self.network = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, 2),  # logits for [suppress, transmit]
        )

    def forward(self, channel_features, hard=False, noisy=True):
        logits = self.network(channel_features)
        if noisy:
            gate_probs = F.gumbel_softmax(logits, tau=self.tau, hard=hard, dim=-1)
        else:
            gate_probs = F.softmax(logits / self.tau, dim=-1)
        gate_open = gate_probs[:, 1:2]  # probability of "transmit"
        return gate_open, logits


class CoordinationGate(nn.Module):
    """
    Gumbel-softmax binary gate conditioned on ISL leadership score + context.

    The ISL coordinator outputs a softmax-attention probability over N agents,
    bounded by ~1/N. This gate converts it into a proper binary decision
    via Gumbel-softmax, architecturally symmetric with semantic/channel gates.

    Input: [leader_score, battery_norm, confidence, current_elev, best_snr, time_to_best] = 6-D
    Output: p_coord ∈ {0, 1} via Gumbel-softmax
    """

    def __init__(self, input_dim=6, hidden_dim=16, tau=1.0):
        super().__init__()
        self.tau = tau

        self.network = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, 2),  # logits for [suppress, transmit]
        )

    def forward(self, coord_features, hard=False, noisy=True):
        logits = self.network(coord_features)
        if noisy:
            gate_probs = F.gumbel_softmax(logits, tau=self.tau, hard=hard, dim=-1)
        else:
            gate_probs = F.softmax(logits / self.tau, dim=-1)
        gate_open = gate_probs[:, 1:2]
        return gate_open, logits


class CPSSAgent(nn.Module):
    """
    CPSS Actor: Triple-gate architecture with learned gate combiner.

    The three gates provide factorized feature extraction:
      1. Semantic Gate     — is the target high-VoI?
      2. Channel Gate      — is the link good enough?
      3. Coordination Gate — should I lead the transmission?

    A learned action head maps [state, g_s, g_ch, g_co] → transmit decision.
    This is strictly more expressive than multiplying gates, while
    preserving the factorization benefits (O(d) vs O(d³) parameters).
    """

    def __init__(self, device, horizon=12):
        super().__init__()
        self.device = device
        self.horizon = horizon

        # ── Component 1: Semantic Gate (VoI assessment) ──────────────────
        self.policy = EdgeAIPolicy(device=device)

        # ── Component 2: Channel Predictor + Channel Gate ────────────────
        self.channel_predictor = OrbitalChannelPredictor(
            input_dim=5, hidden_dim=64, horizon=horizon
        ).to(device)

        self.channel_gate = ChannelGate(
            input_dim=4, hidden_dim=32, tau=1.0
        ).to(device)

        # ── Component 3: ISL Coordinator + Coordination Gate ─────────────
        self.isl = ISLCoordinator(message_dim=5, hidden_dim=32).to(device)

        self.coord_gate = CoordinationGate(
            input_dim=6, hidden_dim=16, tau=1.0
        ).to(device)

        # Learned leader embedding
        self.leader_proj = nn.Sequential(
            nn.Linear(1, 32),
            nn.ReLU(),
            nn.Linear(32, 32),
        ).to(device)

        # ── Action head (LEARNED gate combiner, Option D dual-Bernoulli) ──
        # Input: 517 (state) + 32 (leader_embed) + 3 (gate outputs) = 552
        # Output: 2 logits → [sense_logit, tx_logit]
        #   sense decision dominated by semantic gate (active across full orbit)
        #   tx    decision dominated by channel × coord gates (active at GS passes)
        self.action_mean = nn.Sequential(
            nn.Linear(552, 128),
            nn.ReLU(),
            nn.Linear(128, 64),
            nn.ReLU(),
            nn.Linear(64, 2),  # [sense_logit, tx_logit]
        ).to(device)
        # Initialize sense bias to +1.0 (lean toward imaging early so semantic
        # gate has something to discriminate against). TX bias starts 0.
        nn.init.zeros_(self.action_mean[-1].bias)
        self.action_mean[-1].bias.data[0] = 1.0

        # action = [a_sense, a_tx, ISL_msg(5)] = 7 total
        self.action_log_std = nn.Parameter(torch.zeros(7, device=device))

        # Dual gate-bias: each decision has its own learnable α driven by
        # the gates most causally relevant to it.
        #   sense bias  = α_s * (p_semantic - 0.5)          ← content relevance
        #   tx    bias  = α_t * (p_channel * p_coord - 0.5) ← link quality × coordination
        # Both clamped ≥ 0 during forward pass.
        self.gate_bias_alpha_sense = nn.Parameter(torch.tensor(0.3, device=device))
        self.gate_bias_alpha_tx    = nn.Parameter(torch.tensor(0.3, device=device))

    def forward(self, obs_image, obs_telemetry, obs_neighbors,
                deterministic=False, hard_gates=False,
                mask_channel=False, mask_coord=False):
        """
        Full CPSS forward pass with factorized gate features + learned combiner.

        Args:
            mask_channel: If True, force p_channel=1.0 (for ablation)
            mask_coord:   If True, force p_coord=1.0 (for ablation)

        Returns:
            action:     [B, 6]  — [gate_decision, isl_msg(5)]
            log_prob:   [B]
            state:      [B, 517]
            gate_info:  dict with individual gate outputs for logging
        """
        B = obs_image.shape[0]
        # noisy=True during training (Gumbel noise), False during eval (clean softmax)
        use_noise = not deterministic

        # ── 1. Semantic Gate (VoI) ───────────────────────────────────────
        gate_prob_s, gate_logits_s, combined_state = self.policy(
            {"image": obs_image, "telemetry": obs_telemetry},
            hard=hard_gates, noisy=use_noise
        )
        p_semantic = gate_prob_s  # [B, 1]

        # ── 2. Channel Prediction + Channel Gate ────────────────────────
        trajectory, best_snr, time_to_best = self.channel_predictor(obs_telemetry)
        # NaN guard: if OCP explodes, fall back to telemetry values
        best_snr = torch.nan_to_num(best_snr, nan=0.5)
        time_to_best = torch.nan_to_num(time_to_best, nan=0.5)
        trajectory = torch.nan_to_num(trajectory, nan=0.5)

        current_elev = obs_telemetry[:, 2:3]
        battery_norm = obs_telemetry[:, 0:1]

        channel_features = torch.cat([
            current_elev, best_snr, time_to_best, battery_norm,
        ], dim=1)  # [B, 4]

        p_channel, channel_logits = self.channel_gate(
            channel_features, hard=hard_gates, noisy=use_noise
        )  # [B, 1]

        # ── 3. Predictive ISL Message ───────────────────────────────────
        conf = torch.softmax(gate_logits_s, dim=-1)[:, 1:2]  # [B, 1]
        conf = torch.nan_to_num(conf, nan=0.5)  # guard: gate MLP could have NaN weights

        predictive_msg = torch.cat([
            battery_norm, conf, best_snr, time_to_best, current_elev,
        ], dim=1)  # [B, 5]
        predictive_msg = torch.nan_to_num(predictive_msg, nan=0.0)  # full guard

        # ── 4. ISL Coordination → Coordination Gate ─────────────────────
        # Always use soft ISL — the coord_gate handles binarization
        is_leader, attn_weights = self.isl(
            predictive_msg, obs_neighbors, hard=False
        )

        coord_features = torch.cat([
            is_leader, battery_norm, conf, current_elev, best_snr, time_to_best,
        ], dim=1)  # [B, 6]

        p_coord, coord_logits = self.coord_gate(
            coord_features, hard=hard_gates, noisy=use_noise
        )  # [B, 1]

        # ── 5. Apply ablation masks (if any) ─────────────────────────────
        if mask_channel:
            p_channel = torch.ones_like(p_channel)
        if mask_coord:
            p_coord = torch.ones_like(p_coord)

        # Triple-gate product — used as ADDITIVE BIAS on MLP output.
        # Gates shift the transmit decision boundary without attenuating the state.
        p_transmit = p_semantic * p_channel * p_coord  # [B, 1]

        # ── 6. Learned Action Head (gate-biased combiner) ───────────────
        leader_embed = self.leader_proj(p_coord)  # [B, 32]

        # Stop-gradient on combined_state so the action head CANNOT learn a
        # shortcut from the raw ResNet embedding to the tx decision.  Without
        # this, the MLP bypasses the semantic gate entirely (the embedding is
        # already in combined_state), and g_s collapses to the dataset prior.
        # With stop-grad, the ONLY channel for visual/semantic information in
        # the action head is through p_semantic → g_s forces content-awareness.
        # The critic (which is a separate module) is unaffected.
        actor_input = torch.cat([
            combined_state.detach(),  # [B, 517] — state context (no grad bypass)
            leader_embed,             # [B, 32]
            p_semantic,               # [B, 1]  ← only semantic channel for action head
            p_channel,                # [B, 1]
            p_coord,                  # [B, 1]
        ], dim=1)  # [B, 552]

        mlp_out = self.action_mean(actor_input)  # [B, 2]: [sense_logit, tx_logit]
        sense_mlp = mlp_out[:, 0:1]
        tx_mlp    = mlp_out[:, 1:2]

        # Sense decision: dominated by semantic gate (content relevance).
        # Active across the full orbit — this is where semantic_gate earns its keep.
        sense_bias = self.gate_bias_alpha_sense.clamp(min=0.0) * (p_semantic - 0.5)
        sense_logit = sense_mlp + sense_bias
        p_sense = torch.sigmoid(sense_logit).clamp(1e-6, 1 - 1e-6)

        # TX decision: dominated by channel × coord gates (link feasibility + arbitration).
        # Hard-gated by gs_visible — physically cannot transmit below horizon.
        # Telemetry index 2 = elev_norm = (elevation_deg + 90) / 180.
        tx_gate_signal = (p_channel * p_coord) - 0.5  # [B, 1], centred
        tx_bias = self.gate_bias_alpha_tx.clamp(min=0.0) * tx_gate_signal
        tx_logit = tx_mlp + tx_bias
        elev_norm = obs_telemetry[:, 2:3]
        gs_visible = (elev_norm > 0.528).float()
        p_tx = torch.sigmoid(tx_logit) * gs_visible
        p_tx = p_tx.clamp(1e-6, 1 - 1e-6)

        sense_dist = Bernoulli(p_sense)
        tx_dist    = Bernoulli(p_tx)
        if deterministic:
            a_sense = (p_sense > 0.5).float()
            a_tx    = (p_tx    > 0.5).float()
        else:
            a_sense = sense_dist.sample()
            a_tx    = tx_dist.sample()

        action = torch.cat([a_sense, a_tx, predictive_msg], dim=1)  # [B, 7]
        action = torch.nan_to_num(action, nan=0.0)
        log_prob = (sense_dist.log_prob(a_sense).sum(dim=-1)
                    + tx_dist.log_prob(a_tx).sum(dim=-1))  # [B]

        gate_info = {
            "p_semantic": p_semantic.detach(),
            "p_channel": p_channel.detach(),
            "p_coord": p_coord.detach(),
            "p_transmit": p_transmit.detach(),
            "is_leader_raw": is_leader.detach(),
            "p_sense": p_sense.detach(),
            "p_tx": p_tx.detach(),
            "a_sense": a_sense.detach(),
            "a_tx": a_tx.detach(),
            # Legacy alias — training logs reference "gate_decision" for TX rate.
            "gate_decision": a_tx.detach(),
            "trajectory": trajectory.detach(),
            "best_snr": best_snr.detach(),
            "time_to_best": time_to_best.detach(),
        }

        return action, log_prob, combined_state, gate_info

    def evaluate_actions(self, obs_image, obs_telemetry, obs_neighbors, actions):
        """Re-evaluate log_prob and entropy for stored actions (PPO update)."""
        B = obs_image.shape[0]

        # Full forward to reconstruct action_mean (noisy=True during training)
        gate_prob_s, gate_logits_s, combined_state = self.policy(
            {"image": obs_image, "telemetry": obs_telemetry},
            hard=False, noisy=True  # Gumbel noise for training
        )
        p_semantic = gate_prob_s

        trajectory, best_snr, time_to_best = self.channel_predictor(obs_telemetry)
        best_snr = torch.nan_to_num(best_snr, nan=0.5)
        time_to_best = torch.nan_to_num(time_to_best, nan=0.5)
        current_elev = obs_telemetry[:, 2:3]
        battery_norm = obs_telemetry[:, 0:1]

        channel_features = torch.cat([
            current_elev, best_snr, time_to_best, battery_norm,
        ], dim=1)
        p_channel, _ = self.channel_gate(channel_features, hard=False, noisy=True)

        conf = torch.softmax(gate_logits_s, dim=-1)[:, 1:2]
        conf = torch.nan_to_num(conf, nan=0.5)  # guard: gate MLP NaN
        predictive_msg = torch.cat([
            battery_norm, conf, best_snr, time_to_best, current_elev,
        ], dim=1)
        predictive_msg = torch.nan_to_num(predictive_msg, nan=0.0)  # full guard

        is_leader, _ = self.isl(predictive_msg, obs_neighbors, hard=False)
        coord_features = torch.cat([
            is_leader, battery_norm, conf, current_elev, best_snr, time_to_best,
        ], dim=1)
        p_coord, _ = self.coord_gate(coord_features, hard=False, noisy=True)

        # Additive gate bias — must match forward()
        p_transmit = p_semantic * p_channel * p_coord

        leader_embed = self.leader_proj(p_coord)
        actor_input = torch.cat([
            combined_state.detach(), leader_embed, p_semantic, p_channel, p_coord,
        ], dim=1)  # stop-grad on state — must match forward()

        mlp_out = self.action_mean(actor_input)
        sense_mlp = mlp_out[:, 0:1]
        tx_mlp    = mlp_out[:, 1:2]

        sense_bias = self.gate_bias_alpha_sense.clamp(min=0.0) * (p_semantic - 0.5)
        sense_logit = sense_mlp + sense_bias
        p_sense = torch.sigmoid(sense_logit).clamp(1e-6, 1 - 1e-6)

        tx_gate_signal = (p_channel * p_coord) - 0.5
        tx_bias = self.gate_bias_alpha_tx.clamp(min=0.0) * tx_gate_signal
        tx_logit = tx_mlp + tx_bias
        elev_norm = obs_telemetry[:, 2:3]
        gs_visible = (elev_norm > 0.528).float()
        p_tx = torch.sigmoid(tx_logit) * gs_visible
        p_tx = p_tx.clamp(1e-6, 1 - 1e-6)

        sense_dist = Bernoulli(p_sense)
        tx_dist    = Bernoulli(p_tx)
        a_sense_stored = actions[:, 0:1]
        a_tx_stored    = actions[:, 1:2]
        log_prob = (sense_dist.log_prob(a_sense_stored).sum(dim=-1)
                    + tx_dist.log_prob(a_tx_stored).sum(dim=-1))
        entropy = (sense_dist.entropy().sum(dim=-1)
                   + tx_dist.entropy().sum(dim=-1))

        return log_prob, entropy, p_semantic


# ─── Ablation Variants ───────────────────────────────────────────────────────

class CPSSNoChannel(CPSSAgent):
    """Ablation: CPSS without channel gate (semantic + coordination only).
    The channel gate is masked to 1.0, so the action head never sees
    channel information. Must be TRAINED separately from full CPSS."""

    def forward(self, obs_image, obs_telemetry, obs_neighbors,
                deterministic=False, hard_gates=False, **kwargs):
        return super().forward(
            obs_image, obs_telemetry, obs_neighbors,
            deterministic=deterministic, hard_gates=hard_gates,
            mask_channel=True, mask_coord=False,
        )


class CPSSNoCoord(CPSSAgent):
    """Ablation: CPSS without coordination gate (semantic + channel only).
    The coord gate is masked to 1.0. Must be TRAINED separately."""

    def forward(self, obs_image, obs_telemetry, obs_neighbors,
                deterministic=False, hard_gates=False, **kwargs):
        return super().forward(
            obs_image, obs_telemetry, obs_neighbors,
            deterministic=deterministic, hard_gates=hard_gates,
            mask_channel=False, mask_coord=True,
        )


class CPSSSemanticOnly(CPSSAgent):
    """Ablation: semantic gate only (equivalent to AELC baseline).
    Both channel and coord gates masked. Must be TRAINED separately."""

    def forward(self, obs_image, obs_telemetry, obs_neighbors,
                deterministic=False, hard_gates=False, **kwargs):
        return super().forward(
            obs_image, obs_telemetry, obs_neighbors,
            deterministic=deterministic, hard_gates=hard_gates,
            mask_channel=True, mask_coord=True,
        )


# ─── Evaluation policy for evaluate_modes.py ─────────────────────────────────

def cpss_eval_policy(obs, env, agent, cpss_actor=None, device=None, **kwargs):
    """
    CPSS evaluation policy.

    Uses deterministic=True with additive gate bias architecture.
    The MLP sees full combined_state and the gate product provides an
    additive bias on the output. With this architecture, the MLP mean
    converges near 0 (not -0.80), so deterministic eval works correctly.
    """
    img = torch.tensor(obs["image"], dtype=torch.float32).unsqueeze(0).to(device)
    tel = torch.tensor(obs["telemetry"], dtype=torch.float32).unsqueeze(0).to(device)
    nb  = torch.tensor(obs["neighbor_messages"], dtype=torch.float32).unsqueeze(0).to(device)

    with torch.no_grad():
        action, _, _, _ = cpss_actor(
            img, tel, nb, deterministic=True, hard_gates=False
        )

    return action.squeeze(0).cpu().numpy()


def load_cpss_actor(checkpoint_path, device, horizon=12):
    """Load a trained CPSS actor from checkpoint."""
    actor = CPSSAgent(device=device, horizon=horizon).to(device)
    ckpt = torch.load(checkpoint_path, map_location=device, weights_only=False)
    actor.policy.gate.load_state_dict(ckpt["gate"], strict=False)
    actor.channel_predictor.load_state_dict(ckpt["channel_predictor"])
    actor.channel_gate.load_state_dict(ckpt["channel_gate"])
    actor.isl.load_state_dict(ckpt["isl"])
    if "coord_gate" in ckpt:
        actor.coord_gate.load_state_dict(ckpt["coord_gate"])
    else:
        import warnings
        warnings.warn("[CPSS] No coord_gate in checkpoint — using random init. Retrain required.")
    actor.leader_proj.load_state_dict(ckpt["leader_proj"])
    # Handle old checkpoints with 6-output action_mean vs new 1-output
    try:
        actor.action_mean.load_state_dict(ckpt["action_mean"])
    except RuntimeError:
        import warnings
        warnings.warn("[CPSS] action_mean shape mismatch (old checkpoint). Retrain required.")
    actor.action_log_std.data = ckpt["action_log_std"]

    # Option D dual-alpha restore.
    # New checkpoints have gate_bias_alpha_sense / gate_bias_alpha_tx.
    # Old (pre-Option D) checkpoints only have gate_bias_alpha — fall back
    # to initialising both new alphas to that value.
    if "gate_bias_alpha_sense" in ckpt:
        actor.gate_bias_alpha_sense.data = ckpt["gate_bias_alpha_sense"]
    elif "gate_bias_alpha" in ckpt:
        actor.gate_bias_alpha_sense.data = ckpt["gate_bias_alpha"]
    if "gate_bias_alpha_tx" in ckpt:
        actor.gate_bias_alpha_tx.data = ckpt["gate_bias_alpha_tx"]
    elif "gate_bias_alpha" in ckpt:
        actor.gate_bias_alpha_tx.data = ckpt["gate_bias_alpha"]

    # Restore gate temperatures — training anneals tau from 1.0→0.3,
    # but tau is a plain float, NOT an nn.Parameter, so state_dict misses it.
    # Without this, eval runs with tau=1.0 (noisy) instead of 0.3 (sharp).
    if "tau_semantic" in ckpt:
        actor.policy.gate.tau = ckpt["tau_semantic"]
        actor.channel_gate.tau = ckpt["tau_channel"]
        actor.coord_gate.tau = ckpt["tau_coord"]
        print(f"[CPSS] Restored tau: semantic={ckpt['tau_semantic']:.3f}, "
              f"channel={ckpt['tau_channel']:.3f}, coord={ckpt['tau_coord']:.3f}")
    else:
        # Old checkpoint without saved tau — use training end-state default
        actor.policy.gate.tau = 0.3
        actor.channel_gate.tau = 0.3
        actor.coord_gate.tau = 0.3
        print("[CPSS] Old checkpoint (no tau saved). Using tau=0.3 (training floor).")

    actor.eval()
    return actor
