# sim/force_model.py
#
# Turns the contact solver's Lagrange multipliers into the forces a
# haptic device should render. Pure Python (no SOFA import) so it can be
# unit-tested without a simulation.
#
# Units. SOFA's constraint solver is unit-agnostic; the force unit it
# returns is (stress unit) x mm^2. The guidewire uses youngModulus=45000,
# read here as MPa (45 GPa, a nitinol-like core), which makes one solver
# force unit one newton. That gives physically plausible magnitudes
# (about 0.5-40 mN of wall contact in free navigation); reading the same
# number as kPa would make every force 1000x too small. Change
# FORCE_UNIT_TO_MN if the wire stiffness is ever re-specified.
#
# Solver output is force / dt, not force. Measured with an undamped
# particle held at the contact distance under a known load F0: the
# solver value was 100.6 x F0 at dt=0.01 and 203 x F0 at dt=0.005, i.e.
# F0/dt. The true contact force is therefore (solver value) * dt, which
# ForceModel.update applies.
#
# Solver layout. The scene's only Lagrangian constraints are friction
# contacts, three lines each: (normal, tangent1, tangent2). The test
# suite checks |tangent| <= mu * normal over every contact.

import math

FORCE_UNIT_TO_MN = 1000.0

# Assumed hemostasis-valve / introducer-sheath Coulomb friction. Wall
# friction alone is only tens of micronewtons here, far below what a hand
# feels pushing a wire, so this term carries the baseline. Tunable.
DEFAULT_INTRODUCER_FRICTION_MN = 10.0

# Below this speed the hand is treated as stationary (no direction).
VELOCITY_SCALE_MM_S = 1.0

# Display smoothing of the per-step solver output (sim time).
SMOOTHING_TAU_S = 0.05

_ACTIVE_NORMAL = 1e-12


class ForceSample:
    """One step's forces, all in mN unless the name says otherwise."""

    FIELDS = (
        "wall_contact_mN",        # smoothed total normal force on the wall
        "wall_contact_raw_mN",    # same, unsmoothed
        "max_contact_mN",         # largest single contact (unsmoothed)
        "n_contacts",
        "wall_friction_mN",       # total tangential force at the wall
        "introducer_friction_mN", # modelled valve friction (signed by motion)
        "insertion_mN",           # signed axial resistance at the hand
        "velocity_mm_s",
        "xtip_mm",
    )

    def __init__(self, **values):
        for name in self.FIELDS:
            setattr(self, name, values.get(name, 0.0))

    def as_dict(self):
        return {name: getattr(self, name) for name in self.FIELDS}


def summarize_contacts(lam):
    """lam: flat sequence of (normal, tangent1, tangent2) per contact, in
    solver units. Returns (n_active, sum_normal, max_normal, sum_tangent)."""

    n_active = 0
    sum_normal = 0.0
    max_normal = 0.0
    sum_tangent = 0.0

    for i in range(0, len(lam) - 2, 3):
        normal = float(lam[i])
        if normal <= _ACTIVE_NORMAL:
            continue
        n_active += 1
        sum_normal += normal
        if normal > max_normal:
            max_normal = normal
        sum_tangent += math.hypot(float(lam[i + 1]), float(lam[i + 2]))

    return n_active, sum_normal, max_normal, sum_tangent


class ForceModel:

    def __init__(
        self,
        unit_to_mN=FORCE_UNIT_TO_MN,
        introducer_friction_mN=DEFAULT_INTRODUCER_FRICTION_MN,
        solver_mu=0.05,
        reported_mu=None,
        tau_s=SMOOTHING_TAU_S,
    ):
        self.unit_to_mN = unit_to_mN
        self.introducer_friction_mN = introducer_friction_mN
        # Friction is mu * normal, so the reported friction can be
        # retargeted to a different coefficient without touching physics.
        self.friction_scale = (
            1.0 if reported_mu is None else reported_mu / solver_mu
        )
        self.tau_s = tau_s

        self._previous_xtip = None
        self._wall = 0.0
        self._insertion = 0.0

    def update(self, lam, xtip_mm, dt):
        n_active, sum_n, max_n, sum_t = summarize_contacts(lam)

        to_mN = self.unit_to_mN * dt   # solver value is force / dt
        wall_raw = sum_n * to_mN
        max_contact = max_n * to_mN
        wall_friction = sum_t * to_mN * self.friction_scale

        if self._previous_xtip is None or dt <= 0.0:
            velocity = 0.0
        else:
            velocity = (xtip_mm - self._previous_xtip) / dt
        self._previous_xtip = xtip_mm

        direction = math.tanh(velocity / VELOCITY_SCALE_MM_S)
        introducer = self.introducer_friction_mN * direction
        insertion_raw = direction * wall_friction + introducer

        alpha = 1.0 if dt <= 0.0 else 1.0 - math.exp(-dt / self.tau_s)
        self._wall += alpha * (wall_raw - self._wall)
        self._insertion += alpha * (insertion_raw - self._insertion)

        return ForceSample(
            wall_contact_mN=self._wall,
            wall_contact_raw_mN=wall_raw,
            max_contact_mN=max_contact,
            n_contacts=n_active,
            wall_friction_mN=wall_friction,
            introducer_friction_mN=introducer,
            insertion_mN=self._insertion,
            velocity_mm_s=velocity,
            xtip_mm=xtip_mm,
        )
