# Independent transfer panel

The experimental unit is a complete user request. The scene test starts from a single previously learned cone and cube scene. The text test starts from three existing calendar and integer pathways. Both use the public request harness used by the desktop. The panels and the pass rules were written before the new router served them. The offline teacher receives only the training requests and ordinary fallback evidence. Each comparison uses one observation per case.

## Scene ground truth

The first call seeded an empty, isolated store. Inkling wrote the original Three.js module. Both the teacher image and the reconstructed binary program were rendered in separate sandbox jobs at 1024 × 768 with software WebGL. Their SHA-256 hashes agree. The scene contains a cone on the left, a cube on the right, a floor and a decorative rim added by Inkling. Only the cone and cube have language-editable material ports.

The panel changes color, action verb, article and the cube/box alias. Seven controls change the subject, orientation, polarity, contacts, object count or direction specificity. A correct positive must execute the seed graph with no Inkling positions after a process restart. The source and PNG are independently generated on every positive. Each negative must defer in ANPM-only mode.

The PNG oracle derives two disjoint object masks in the seed image from the strongly blue pixels in the left half and strongly red pixels in the right. Dimensions are 1024 × 768. It verifies horizontal separation and expected silhouette (a narrowing apex on the cone, approximate constant width on the box). At least 82% of each mask must show the requested color dominance. When a color changes at least 80% of the mask must change by more than eight intensity levels. At least 99.5% of pixels outside both object boxes with a seven-pixel border must remain within two levels of their reference value. Implementation and thresholds are fingerprinted in frozen-grader.sha256. This measures visible shape, layout stability, and color transfer on these two specific shapes. It cannot measure artistic quality, broader geometric semantics or arbitrary image correctness.

## Text ground truth

Each arm sends the same clock, timezone and prompt to ask_moc. Inputs are independent temporary copies of the same arm's persisted store so a missed evaluation item can never train the following item. During this panel the Python mock intercepts only an actual call to the native teacher. A safe miss appears as a captured boundary rather than a fabricated model response. The training run separately supplies real teacher calls without this interception.

The date oracle accepts the stated English weekday and corresponding date in either long form or ISO. Date and integer formats may include a terminal period. The numerical and date positives vary operand values, relative references and the reference instant. Separate controls ask to negate action, omit an operand, add a second operation or invent an alphabet. The result table distinguishes a genuine accepted answer, a deferral with a captured call, and an incorrect answer. The nine missed calls at baseline include four intended controls.

## Reproduction

From WSL checkout, run the study with the repository environment via bash scripts/dev.sh run python. The seed-store directory contains the identical previously admitted scene record; text-seed contains the two calendar and one integer checkpoint. exercise.py takes a domain, arm name, and store path (a new arm directory is required). grade.py accepts the same domain and arm name. cycle.py takes a new run label; it copies the seed files before calling ordinary foreground and automatic background paths and never calls the worker directly. Ordinary real teaching requires the local Inkling service. The grader reads PNGs using the repository's pinned offline decoder.
