# Eight study tracks

The study has two anatomy families. The four tracks in each family are mirrored participant presentations of the **same** SOFA scene, not four different collision meshes. Vessel, targets, and wire are reflected together in the detector projection; this keeps insertion distance, guidewire chirality, commands, and contact mechanics the same within each family. The legacy `--phantom`/`--variant` physical-mirror presets keep their prior meaning.

| Track | Anatomy | Detector reflection |
|---|---|---|
| `distal-a` | Phantom 3-style distal tree | None |
| `distal-b` | Same distal tree | Front |
| `distal-c` | Same distal tree | Top |
| `distal-d` | Same distal tree | Front and top |
| `fork-a` | Extended forked distal tree | None |
| `fork-b` | Same extended tree | Front |
| `fork-c` | Same extended tree | Top |
| `fork-d` | Same extended tree | Front and top |

The study distal tree (phantom 8) keeps the original five goals and four distractors. Its middle arm has a gentle lateral offset so the symmetric wings do not cause duplicate detector layouts. The forked tree (phantom 9) places a fork at all five former goal positions. At each fork a new shorter arm is unscored and the longer arm carries its corresponding goal, 5 mm before its end. The four original distractors are preserved. There are five scored goals in either family and 14 terminal arms in the forked family. The two families intentionally differ in navigation length and decision count; only the four layouts *within* a family are matched.

Set up the native SOFA/Python environment as described in [PARTICIPANT_DISPLAY.md](PARTICIPANT_DISPLAY.md). Run one track at a time:

```sh
STUDY_TRACK=distal-a sh scripts/launch_participant.sh

STUDY_TRACK=fork-d PARTICIPANT_INPUT=serial MS_PORT=/path/to/serial \
  sh scripts/launch_participant.sh --baud=115200 --translation-scale=1.0 --rotation-scale=1.0
```

`STUDY_TRACK` selects the canonical anatomy and takes precedence over `--phantom` and `--variant`. It is recorded in the serial log and available in `/geometry` as `phantom.track`; the participant header does not show the track ID. Open `http://127.0.0.1:8765/participant` for the mirrored biplane view. The optional SOFA desktop window shows the canonical (unmirrored) physics scene, not the study detector layout.

## Validation

- `python3 tests/test_study_tracks.py`: distinct detector layouts, entrance orientation, paired fork arms, longer scored continuation, and sampled geometric separation from unrelated distal branches.
- `python3 tests/test_views.py`: existing projection/orientation checks across all registered phantoms and variants.
- `python3 tests/validate_study_branch_access.py` in native SOFA with NumPy: checks the collision mesh is closed with inward-facing normals, and checks continuous shaft-radius clearance and insertion budget along the authored centerline to 5 mm before every terminal end. This covers all 9 distal and 14 forked routes, including the five scored goals per family. Each family's four displays share that mesh. This establishes geometric clearance, not that the simulated wire can be steered along every route.
- `python3 tests/validate_study_tracks.py` in the matching native SOFA/Python environment: a common 140-frame insertion/rotation/retraction replay produced matching tip trajectories and insertion limits within each family. This smoke replay does **not** navigate to all the terminal goals. Pilot the five longer-arm tasks with the real controller before using the tracks for participant data.

## Performance checks

`python3 tests/benchmark_mesh_startup.py` compares cold mesh builds with NumPy. It checks exact vertices and triangle ordering before reporting timings. On the measured ARM64 run, the distal mesh took 0.13 s versus 0.41 s with dense sampling; the forked mesh took 0.14 s versus 0.92 s. This is cold mesh generation only, not steady-state physics time. Cached launches skip this work.

`python3 tests/benchmark_study_physics.py` in native SOFA compares collision-tree depths 10, 12, 14 and 16 over the same insertion/rotation/retraction replay. Depths 10 and 12 changed some contact frames with no meaningful improvement at depth; 16 matched poses and contact output but did not consistently improve timing. The participant launcher therefore retains depth 14. The test reached deep insertion but did not pilot the longest terminal arms.
