"""Shared ISL message schema.

Kept in its own module so the environment and the policy cannot drift apart on
field order, and so neither has to import the other.

Causality: `tx_intent` is the sender's decision from the PREVIOUS step. A peer
cannot observe an intent formed in the same simultaneous action, so advertising
this step's would leak. `message_age` states how stale the packet is: one step
for a packet heard now, larger for a cached one from a peer out of range.

Exactness: `target_cell` and `target_window` are quantised, so an exact
same-target test is a tolerance comparison far below the quantisation step
rather than a lossy similarity. `target_sin`/`target_cos` additionally give the
network a smooth encoding of the cyclic grid.
"""

ISL_FIELDS = (
    "valid",              # sender holds a target and could act on it
    "target_sin",         # cyclic longitude encoding, for smooth learning
    "target_cos",
    "target_band",        # quantised latitude band, for exact match
    "target_cell",        # quantised longitude cell, for exact match
    "target_window",      # quantised capture window, for exact match
    "request_id",         # explicit customer task identity, quantised
    "packet_age",         # age of the buffered packet
    "tx_intent",          # PREVIOUS step's transmit decision
    "message_age",        # steps since this message was generated
    "semantic_score",     # sender's g^S
    "channel_score",      # sender's predicted decode probability
    "battery",
    "delivery_age",       # sender's belief about when this target last landed
)
ISL_MESSAGE_DIM = len(ISL_FIELDS)
ISL_INDEX = {name: i for i, name in enumerate(ISL_FIELDS)}

# Fields that must all agree for two packets to describe the same target.
ISL_TARGET_KEY_FIELDS = ("target_band", "target_cell", "target_window")

# Under explicit tasking the customer request is the unit of contention, so
# sender election matches on it directly rather than inferring identity from
# geography. Carried as its own field rather than overloaded onto
# target_window, whose meaning is a capture-time window.
ISL_REQUEST_KEY_FIELDS = ("request_id",)
# Requests are numbered within an episode; this modulus keeps the field bounded
# while staying exact for any realistic episode.
ISL_REQUEST_MODULUS = 65536

# Exact-match tolerance for the quantised identity fields.
#
# The 2D cell is carried as separate latitude and longitude components rather
# than one linear index. A linear index over ~1.3M cells has a quantisation
# step of 7.7e-7, which is below this tolerance and also close to float32
# resolution, so distinct cells would compare as equal. Split into components
# the coarsest step is ~1.4e-4 for longitude, two orders of magnitude above
# the tolerance, and the comparison is exact again.
ISL_MATCH_TOL = 1e-5

# Legacy message width, retained so pre-schema checkpoints still load.
LEGACY_MESSAGE_DIM = 5
