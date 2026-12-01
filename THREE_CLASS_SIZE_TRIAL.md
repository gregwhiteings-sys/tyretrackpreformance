# Three-class belt-size production trial — 1 December 2026

This build uses existing OAK tyre detections and tracking. It adds no neural network, CPU classifier or per-tyre JPEG capture. Original OAK visual votes are retained in Admin → AI Review, as metadata. Classification does not add count events.

| Provisional class | Measured outside diameter | Used-tyre estimate | EPU |
|---|---|---|---|
| Passenger | Below 680 mm | 8 kg | 1 |
| Standard SUV | 680 to below 760 mm | 12 kg | 1.5 |
| Heavy 4x4 / light truck | 760 mm and above, within measurement limits | 16 kg | 2 |
| No reliable measurement | Passenger default, explicitly flagged in AI Review | 8 kg | 1 |

These are operational size bins, not validated vehicle/construction identities. Passenger, SUV and 4WD diameters overlap. Light-truck construction cannot be established by diameter. Classification and estimated weights must be checked against identified site tyres. No accuracy percentage is claimed.

## Operation tomorrow

1. Install the portable build using the existing application data folder. Back up that folder first. Never overwrite it with demonstration data.
2. In Admin, `3-class SIZE TRIAL · production` is on by default for OAK. Confirm belt width is 1180 mm. Use the existing belt-edge preview/setup to check the *inside* edges of the usable black belt at top and bottom; the confirmed physical width does not itself verify camera calibration.
3. Production cards show Passenger, SUV and 4x4 size classes. Labels include SIZE / SIZE TRIAL. Optional tyre labels show estimated mm or Passenger default. Original OAK output is available only in Admin review.
4. The first accepted line crossing reserves one count. The worker gathers up to 30 further processed frames (or five seconds) for a stable measurement and commits that one count with its original crossing timestamp. A valid estimate normally requires five accepted samples. Totals can lag a few seconds. Unmeasurable cases become Passenger at the deadline, shutdown or tracker recovery. No historical count rows are rewritten.
5. Overlap +1, counting lines, FOD, camera inference and recording settings are unchanged. Overlap corrections still use Passenger weight. Size evidence rejects intersections with other detected tyres, clipped boxes, poor pose, stale measurements and unstable widths; undetected occlusions remain a limitation.
6. Review a selection of correctly identified tyres in each class plus leaning/nested cases. Admin records include original vote, production class, diameter, calibration, count/measurement frames, policy and fallback flag. They contain no new per-tyre snapshots. Keep independent site footage for visual review.
7. If the class split looks wrong, untick `3-class SIZE TRIAL · production` in Admin. New crossings use the old OAK classifier; already accepted pending crossings finish once, and existing totals are not relabelled. Legacy counts are shown separately in report tables and as a legacy subtotal beside the dashboard weight.

## Data compatibility

New canonical keys are `standard_suv` and `heavy_4x4`. Historical `4x4` / `SUV` aliases remain the old combined class at 16 kg / 2 EPU; historical full-size `truck` remains 45 kg / 5 EPU. They are not converted into the new classes. Passenger remains 8 kg / 1 EPU. New reports show separate legacy rows where needed, explicit class counts, shares, estimated tonnes and fractional EPU. Hour/day/week weight accumulation uses the new factors. The existing web dashboard receives its combined SUV/4x4 total and correct weight/EPU; its visual categories have not been redesigned into three new cards in this Windows release.
