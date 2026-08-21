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

import math
import os
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.distributions import Bernoulli

from agent_policy import EdgeAIPolicy
from isl_coordinator import ISLCoordinator
from channel_predictor import OrbitalChannelPredictor
from isl_schema import (ISL_INDEX, ISL_MATCH_TOL, ISL_MESSAGE_DIM,
                        ISL_TARGET_KEY_FIELDS, LEGACY_MESSAGE_DIM)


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

    def __init__(self, device, horizon=12, decision_rule="combiner", schema_version=1):
        """
        decision_rule:
            "combiner"     — the deployed rule for every previously reported
                             result: a learned action head over the state, the
                             leader embedding and the three gate values, with an
                             additive bias alpha_t * (p_channel * p_coord - 0.5).
                             Retained so published checkpoints reproduce exactly.
            "log_product"  — the corrected rule. Transmission thresholds the log
                             of the gate product, which is the monotone transform
                             of the Neyman-Pearson product statistic:

                                 a_tx = m(x) * 1[ log g^S + log g^C + log g^N
                                                  > log tau ]

                             m(x) is the ground-station visibility mask, kept as
                             an explicit physical feasibility constraint OUTSIDE
                             the learned factorization. Working in logs also
                             removes the gradient starvation of the centred
                             product, where each gate's gradient is scaled by the
                             other gates and small values reinforce themselves.
        """
        super().__init__()
        self.device = device
        self.horizon = horizon
        # schema_version 1 is the pre-correction 5-field message the published
        # checkpoints carry; 2 is the target-aware schema.
        self.schema_version = schema_version
        self.message_dim = (ISL_MESSAGE_DIM if schema_version >= 2
                            else LEGACY_MESSAGE_DIM)
        # Coordination features under schema 2: leadership, the agent's own
        # novelty/value/link/battery context, and what same-target peers are
        # doing. Under schema 1 the original six.
        self.coord_input_dim = 10 if schema_version >= 2 else 6
        if decision_rule not in ("combiner", "log_product"):
            raise ValueError(f"Unknown decision_rule '{decision_rule}'")
        self.decision_rule = decision_rule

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
        self.isl = ISLCoordinator(message_dim=self.message_dim, hidden_dim=32).to(device)

        self.coord_gate = CoordinationGate(
            input_dim=self.coord_input_dim, hidden_dim=16, tau=1.0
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
        self.action_log_std = nn.Parameter(torch.zeros(2 + self.message_dim, device=device))

        # Dual gate-bias: each decision has its own learnable α driven by
        # the gates most causally relevant to it.
        #   sense bias  = α_s * (p_semantic - 0.5)          ← content relevance
        #   tx    bias  = α_t * (p_channel * p_coord - 0.5) ← link quality × coordination
        # Both clamped ≥ 0 during forward pass.
        self.gate_bias_alpha_sense = nn.Parameter(torch.tensor(0.3, device=device))
        self.gate_bias_alpha_tx    = nn.Parameter(torch.tensor(0.3, device=device))

        # Corrected rule: a single learned threshold on the log-product score,
        # with a temperature that keeps the indicator differentiable during
        # training. log_tau is initialised near the product of three
        # indifferent gates, log(0.5^3).
        self.log_tau = nn.Parameter(torch.tensor(3.0 * math.log(0.5), device=device))
        self.log_product_temperature = nn.Parameter(torch.tensor(1.0, device=device))

    def forward(self, obs_image, obs_telemetry, obs_neighbors,
                obs_own_message=None,
                deterministic=False, hard_gates=False,
                mask_channel=False, mask_coord=False,
                coord_override=None):
        """
        Full CPSS forward pass with factorized gate features + learned combiner.

        Args:
            mask_channel: If True, force p_channel=1.0 (for ablation)
            mask_coord:   If True, force p_coord=1.0 (for ablation)
            coord_override: [B, 1] analytic g^N to use in place of the learned
                coordination gate. This is how the analytic marginal-value rule
                becomes the deployed coordination factor: it is computed from
                the satellite's own belief and the packets it received, so it
                is as decentralised as the gate it replaces, and it carries no
                gradient — the factor is a fixed quantity the rest of the
                policy learns around rather than a head being trained.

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

        if self.schema_version >= 2:
            # Under the target-aware schema the packet is built by the
            # environment from state the sender legitimately holds, so the
            # policy consumes it rather than inventing it. Advertising a
            # self-generated intent here would leak this step's decision.
            if obs_own_message is None:
                raise ValueError(
                    "schema_version>=2 requires obs_own_message; the ISL packet "
                    "is produced by the environment, not by the policy")
            predictive_msg = torch.nan_to_num(obs_own_message, nan=0.0)
        else:
            predictive_msg = torch.cat([
                battery_norm, conf, best_snr, time_to_best, current_elev,
            ], dim=1)  # [B, 5]
            predictive_msg = torch.nan_to_num(predictive_msg, nan=0.0)

        # ── 4. ISL Coordination → Coordination Gate ─────────────────────
        # Always use soft ISL — the coord_gate handles binarization
        is_leader, attn_weights = self.isl(
            predictive_msg, obs_neighbors, hard=False
        )

        if self.schema_version >= 2:
            coord_features = self._coordination_features(
                predictive_msg, obs_neighbors, is_leader)
        else:
            coord_features = torch.cat([
                is_leader, battery_norm, conf, current_elev, best_snr, time_to_best,
            ], dim=1)  # [B, 6]

        if coord_override is not None:
            p_coord = coord_override.to(coord_features.dtype).view(-1, 1)
        else:
            p_coord, _ = self.coord_gate(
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
        # Ground-station visibility is a physical feasibility constraint, not a
        # learned factor. It multiplies whichever decision rule is in force and
        # is reported separately in the gate diagnostics.
        elev_norm = obs_telemetry[:, 2:3]
        gs_visible = (elev_norm > 0.528).float()

        if self.decision_rule == "log_product":
            # Corrected rule: one threshold on the product statistic, taken in
            # the log domain. d(log p)/dp = 1/p, so a small gate receives an
            # amplified gradient instead of one scaled by the other gates.
            eps = 1e-6
            log_score = (torch.log(p_semantic.clamp_min(eps))
                         + torch.log(p_channel.clamp_min(eps))
                         + torch.log(p_coord.clamp_min(eps)))
            temperature = self.log_product_temperature.clamp(min=0.05)
            tx_logit = (log_score - self.log_tau) / temperature
        else:
            tx_gate_signal = (p_channel * p_coord) - 0.5  # [B, 1], centred
            tx_bias = self.gate_bias_alpha_tx.clamp(min=0.0) * tx_gate_signal
            tx_logit = tx_mlp + tx_bias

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

        # Schema 2 messages are environment-generated, so the action is just
        # the two decisions; the slots are kept for shape compatibility.
        action = torch.cat([a_sense, a_tx, predictive_msg], dim=1)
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
            "gs_visible": gs_visible.detach(),
            "tx_logit": tx_logit.detach(),
        }

        return action, log_prob, combined_state, gate_info

    def _coordination_features(self, own_message, neighbor_messages, is_leader):
        """Coordination context from the agent's own packet and its peers'.

        Same-target peers are found by exact comparison on the quantised cell
        and window fields, so this is a genuine collision test rather than a
        similarity. Invalid peer rows are masked out, and every quantity comes
        from a packet the agent actually received.
        """
        valid = neighbor_messages[:, :, ISL_INDEX["valid"]]                  # [B, K]

        # A peer holds the same target only when every identity component
        # agrees. Comparing on a subset would merge different places.
        same = (valid > 0.5)
        for field in ISL_TARGET_KEY_FIELDS:
            own_field = own_message[:, ISL_INDEX[field]].unsqueeze(1)
            same = same & (
                torch.abs(neighbor_messages[:, :, ISL_INDEX[field]] - own_field)
                < ISL_MATCH_TOL)
        same = same.float()                                                  # [B, K]

        def peer_max(field):
            values = neighbor_messages[:, :, ISL_INDEX[field]] * same
            return values.max(dim=1, keepdim=True).values

        contenders = same.sum(dim=1, keepdim=True)
        return torch.cat([
            is_leader,
            own_message[:, ISL_INDEX["delivery_age"]].unsqueeze(1),
            own_message[:, ISL_INDEX["packet_age"]].unsqueeze(1),
            own_message[:, ISL_INDEX["semantic_score"]].unsqueeze(1),
            own_message[:, ISL_INDEX["channel_score"]].unsqueeze(1),
            own_message[:, ISL_INDEX["battery"]].unsqueeze(1),
            torch.clamp(contenders / 4.0, 0.0, 1.0),   # how crowded this target is
            peer_max("channel_score"),                 # is a rival better placed?
            peer_max("tx_intent"),                     # did a rival just send?
            peer_max("delivery_age"),                  # does a rival think it is stale?
        ], dim=1)                                      # [B, 10]

    def evaluate_actions(self, obs_image, obs_telemetry, obs_neighbors, actions,
                         obs_own_message=None, coord_override=None):
        """Re-evaluate log_prob and entropy for stored actions (PPO update).

        `coord_override` must be the value the rollout actually used. Letting
        the update recompute it — or fall back to the learned gate — would score
        the stored actions under a different policy than the one that took them,
        which is exactly the ratio PPO's importance weighting assumes away.
        """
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
        if self.schema_version >= 2:
            if obs_own_message is None:
                raise ValueError("schema_version>=2 requires obs_own_message")
            predictive_msg = torch.nan_to_num(obs_own_message, nan=0.0)
        else:
            predictive_msg = torch.cat([
                battery_norm, conf, best_snr, time_to_best, current_elev,
            ], dim=1)
        predictive_msg = torch.nan_to_num(predictive_msg, nan=0.0)  # full guard

        is_leader, _ = self.isl(predictive_msg, obs_neighbors, hard=False)
        if self.schema_version >= 2:
            coord_features = self._coordination_features(
                predictive_msg, obs_neighbors, is_leader)
        else:
            coord_features = torch.cat([
                is_leader, battery_norm, conf, current_elev, best_snr, time_to_best,
            ], dim=1)
        if coord_override is not None:
            p_coord = coord_override.to(coord_features.dtype).view(-1, 1)
        else:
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

        if self.decision_rule == "log_product":
            eps = 1e-6
            log_score = (torch.log(p_semantic.clamp_min(eps))
                         + torch.log(p_channel.clamp_min(eps))
                         + torch.log(p_coord.clamp_min(eps)))
            tx_logit = (log_score - self.log_tau) / self.log_product_temperature.clamp(min=0.05)
        else:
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

        # All three gate values are returned so the PPO update can apply
        # per-slice calibration losses, not only the semantic one.
        return log_prob, entropy, p_semantic, p_channel, p_coord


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


def load_cpss_actor(checkpoint_path, device, horizon=12, decision_rule=None):
    """Load a trained CPSS actor from checkpoint.

    decision_rule: None reads the rule the checkpoint was trained under,
    defaulting to "combiner" for checkpoints saved before the corrected rule
    existed, so published results keep reproducing. Pass a value explicitly to
    evaluate a checkpoint under a different rule.
    """
    ckpt_peek = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    if decision_rule is None:
        decision_rule = ckpt_peek.get("decision_rule", "combiner")
    schema_version = int(ckpt_peek.get("schema_version", 1))
    actor = CPSSAgent(device=device, horizon=horizon, decision_rule=decision_rule,
                      schema_version=schema_version).to(device)
    ckpt = ckpt_peek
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

    # Corrected-rule parameters are absent from pre-correction checkpoints;
    # their initialised values are correct in that case.
    for name in ("log_tau", "log_product_temperature"):
        if name in ckpt:
            getattr(actor, name).data = ckpt[name].to(device)

    actor.eval()
    return actor
