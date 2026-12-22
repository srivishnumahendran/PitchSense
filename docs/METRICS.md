# Metric definitions and limitations

PitchSense derives every number from detections in a **single broadcast or
tactical camera view**. Nothing has been validated against ground-truth tracking
data, so **all metrics are estimates**. Treat them as a visual aid for reviewing a
clip, not as measurements. No accuracy figure is claimed anywhere in this
project.

| Metric | Definition (as implemented) | Main limitations |
|---|---|---|
| **Pitch coordinates (m)** | Bottom-centre of each player box (or the ball box), projected through a homography fitted with RANSAC to the detected pitch landmarks (29 classes, at least 4 needed). The pitch is assumed to be 105 × 68 m. When a frame has too few landmarks, the previous homography is reused (`fallback-last`). When there has never been one, the frame has **no** pitch coordinates. | Errors grow with distance from the camera and with landmark mistakes. Camera cuts and replays in highlight footage break the geometry. A fixed pitch size is assumed. |
| **Possession %** | For each frame, a player "owns" the ball when their (padded) box overlaps the ball box. Ownership changes only when a player of the other team overlaps. With no overlap, the last owner carries forward ("sticky"), for up to 30 frames while the ball is lost. Percentage = frames owned by the team ÷ frames with an owner. | This measures **box-overlap time, not true possession**. Missed ball detections and team-label errors bias it. |
| **Distance covered (m)** | Sum of frame-to-frame displacements of a track's pitch position. Steps across gaps over 0.5 s, and steps implying more than 12 m/s, are discarded (treated as projection noise or ID swaps). | It depends on homography quality and track continuity. ID switches split one player's distance into several tracks. |
| **Average speed (m/s)** | Counted distance ÷ the time spanned by the counted steps. | Same as distance. |
| **Top speed (m/s)** | Fastest path speed over a sustained **1-second** window of uninterrupted valid steps (never a single-frame jump). Capped by construction at 12 m/s. | 0 for tracks shorter than 1 s. Smoothing noise can still inflate it slightly. |
| **Territory / zones / heatmaps** | Share of projected player positions falling in each pitch zone. | Only on-screen players are counted: a broadcast camera shows part of the pitch. |
| **Passes / pass network** | A change of ball owner between two players of the same team, within distance and time limits. | Depends on ball detection. Short or aerial passes are often missed. |
| **xG ("tracking proxy")** | **Not** event-data xG. There are no shot labels. "Chance events" are danger peaks: ball near goal, moving toward it, under team ownership. Each is scored by distance, angle and blockers, with a cooldown between events. | A heuristic. Not calibrated against real shot outcomes. Labelled `tracking_proxy` in the UI. |
| **Win expectancy** | Independent Poisson model using the two xG totals as goal rates. | Inherits every xG limitation. An illustration, not a prediction. |
| **Team / role labels** | Kit-colour clustering per detection, then whole-clip identity linking and team/role assignment by the stabiliser (two-pass). | Similar kits, heavy occlusion and referees in team-like colours cause errors. |

## Timing

- All times derive from the source video's frame rate (`CAP_PROP_FPS`).
- Every processed frame produces exactly one frame in each output video, so the
  outputs share the source's fps and frame count. Tests assert this.
- Live processing analyses every frame (`process_every_n = 1`). In the analytics,
  `frame_idx` counts processed frames from 1.

## What is *not* available

- No accuracy, precision or recall numbers. The project contains training logs
  (`models/keypoint_model/26n_pipeline/no_aug/results.csv`) but no held-out
  evaluation of the full pipeline.
- No speed or distance when pitch calibration is unavailable. Those frames
  simply have no pitch coordinates.
