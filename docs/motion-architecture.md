# Motion programming architecture

## Current data flow

```text
Editable instructions → Program → timed Sample objects → STEP collision checks
                                                          ├─ run manifest
                                                          └─ desktop playback
```

[ProgramEditor](../src/desktop/program.py) edits a list of relative moves.
[Program](../src/sim/program.py) validates that list, builds a track per part
and generates synchronized poses. [The worker](../src/sim/motion.py) consumes
the sample stream, applies each transform to the original STEP solids and
emits checked frames. [Playback](../src/desktop/motion.py) renders those frames.
The displayed triangle mesh has no role in the collision verdict.

### Version 1 documents

See the [worked example](examples/door-and-rail.json). A desktop file contains
`version`, `model_sha256` and `moves`. The hash binds part IDs to the exact
STEP input, including for generic imports with ordinal solid IDs. The editor
checks the file against the preview. The worker independently checks the
current model against the preview hash before testing.

| Move field | Interpretation |
|---|---|
| `part` | ID from the STEP preview |
| `kind`, `axis` | Translate or Rotate along or about model X, Y or Z |
| `amount` | Signed relative mm or degrees |
| `pivot_mm` | Fixed world XYZ point on the rotation axis |
| `start_s`, `duration_s` | Absolute start and positive elapsed time in seconds |
| `steps` | Positive count of equal sampling intervals |

Each command has constant linear or angular rate. Instant changes of rate
are permitted. The clock merges exact rational subdivisions of decimal
command times, including time zero and all start and end times. This avoids
losing a boundary when tracks have different resolutions. Playback reports
seconds as floating-point values. The fast single-move workflow assigns a
nominal tenth of a second per step for compatibility with the earlier player.
The [editor](../src/desktop/program.py) uses four decimal places and accepts
up to 1,000 intervals per move. The [program validator](../src/sim/program.py)
rejects totals above 10,000 requested intervals without reducing resolution.

### Pose and evidence contract

For translating axis-aligned STEP boxes, [the sweep check](../src/sim/sweep.py)
intersects the intervals of strict overlap along all three axes using relative travel.
The manifest records each positive interval in `results.box_overlap_windows` in
seconds, clipped at command sample boundaries. If neither endpoint overlaps,
the scanner adds the midpoint of the overlap interval to the replay for an
OpenCASCADE intersection check. Face contact alone does not count. A turn
exceeding half a revolution within one interval gets an extra pose at its first
half-turn. This does not resolve rotation continuously. After a part rotates it
leaves the box calculation. All original samples and conservative checks remain.

A sample carries time in seconds, a mapping from every driven part ID to
a 3 × 4 rigid transform and the IDs whose point paths may be nonlinear since
the preceding sample. For each original model point, the transformed point
is `R @ point + t` with translation in mm. World-space changes multiply on the
left. Rotation about pivot `p` uses translation `p - R @ p`. A part retains
its accumulated pose after the final move.

The worker compares every driven solid against other parts, including other
driven solids, once per pair per sample. Solids belonging to the same part
share a rigid transform. The STEP kernel checks candidate pairs for positive
common volume. Face seating is allowed. Bounding boxes covering both endpoints
enclose the linear path of each point during a translation interval.

For [arbitrary STEP solids](../src/sim/intervals.py), the checker interpolates
each body's bounding box over the same time interval. For rotation it expands
the two coordinates perpendicular to the pivot axis by a bound on the arc's
deviation from its chord. The derivation is in the implementation. A pair
can be cleared if the boxes cannot overlap at a common time.

For disjoint endpoint boxes the checker also probes intermediate poses.
It tests the middle of the possible crossing window for translation. For
turns it bisects candidate intervals up to the [implemented search depth](../src/sim/intervals.py).
The manifest lists added times in `results.bounds_probe_times_s`. Only
a positive STEP intersection confirms a collision. A short crossing can still
be missed, particularly when endpoint boxes already overlap. Any remaining
possible interval requires review in the absence of a failure or error.
Dynamic solver samples lack a prescribed path and remain uncertain between
poses. See the [crossing, clearance and shared-motion tests](../tests/test_motion.py).

Each run starts with an incomplete manifest. Completed records contain the
model digest, instructions, timed transforms, interval warnings, overlap
bounds, volume, body IDs, errors and wall timings. Playback may pause while
the worker continues. Cancelling leaves an incomplete record. Scrubbing
shows only calculated samples. No dynamics, force or material response is
inferred from a collision.

## Dynamic scenarios

[Mechanism](../src/sim/mechanism.py) feeds the same sample consumer with
MuJoCo poses. The [scenario gate](../src/gate/scenario.py) resolves material,
DC circuit and magnetic inputs first. It records timed positions, contacts,
effort loss and target checks in the parent manifest. The desktop replays
the completed history. [Supported models and units](scenarios.md) describe
the current limits.

## Further motion work

The following table describes longer-term design goals.

| Layer | Responsibility |
|---|---|
| Assembly relationships | Store confirmed rigid attachments, joint frames, travel limits, transmission ratios and units against stable part IDs. Preserve the evidence and confirmation state of inferred connections. |
| Actuator commands | Address a joint or motor by ID and time. Keep position targets, torque commands and electrical inputs distinct. |
| Kinematics | Resolve driven coordinates through confirmed relationships. Report disconnected, ambiguous and overconstrained paths. Emit synchronized world poses with conservative interval flags. |
| Dynamics and controls | Integrate forces, inertia, contact and controller state. Preserve requested and achieved trajectories separately. Mark solver failures, limits and missing parameters. |
| Electrical and field models | Exchange voltage, current, mechanical speed, torque and temperature on an explicit clock. Attach field data to mesh and time references, together with material inputs and solver provenance. |

A future motion source can feed the same sample consumer after validating its
units, transforms and timestamps. Its run must identify the source, record
inputs and model limitations, and preserve the solver's actual time grid.
Continuous collision guarantees would require additional evidence about
motion between samples. A motor model needs explicit connection and physical
data before it can support claims about achieved movement.
