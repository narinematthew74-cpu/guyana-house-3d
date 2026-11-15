# Independent local-evaluation fixtures

`independent-review-scenario.json` and `cedar-review-plan.svg` are original authored synthetic UI geometry, known half-scale source/prepared registration, explicit blocked/unknown-frame cases, injection text and artificial privacy sentinels. They are not neural predictions, private user drawings, benchmark accuracy or training inputs.

`node-dom-review-harness.js` extracts and executes the **actual generated inline JavaScript** in Node's VM with native-like element/select/event/SVG behavior. It tests case switching, overlays, source inverse registration, layer/class filters, arm visibility, candidate focus/fit, blocked cases and unknown source frames. It traps network calls and checks that injected report text never executes. It also checks separate-panel fallback for different registrations or source identities.

This harness does not implement browser layout, actual keyboard/pointer navigation, accessibility, CSP enforcement, file-origin behavior or Windows/WebView2. The optional real Playwright check is explicitly skipped when no browser binary exists. Static tests independently verify the generated CSP hash and script-data escaping. Any lead-performed real-browser observations are reported separately.

The independent Python tests construct temporary repository/pin/project/intake/ZIP inputs and invoke the actual modules/CLIs. Inert checkpoint bytes are used only for hash/configuration checks and are never loaded as model weights. Generated HTML/ZIPs, rasters and raw reports remain outside committed source.
