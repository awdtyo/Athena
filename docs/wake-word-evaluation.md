# Wake-Word Evaluation and Extension Point

## Decision for Phase 8

Wake-word runtime is **deferred**. Phase 8 adds a documented evaluation, a clean backend extension point and honest status reporting, but does **not** install a wake-word library, open a microphone, capture background audio or start any listener. `GET /system/status` reports:

- `implemented: false`
- `listening: false`
- `status: "deferred"`
- `reason: "wake_word_runtime_deferred"`
- `candidate: "openWakeWord"`
- `extension_point: "backend.app.wake_word.WakeWordDetector"`
- `evaluation_document: "docs/wake-word-evaluation.md"`

Setting `ATHENA_WAKE_WORD_ENABLED=true` does not start listening in Phase 8. The deferred placeholder still reports `listening: false` and refuses `start()` with `wake_word_runtime_deferred`.

## Candidate comparison (preliminary)

This is an initial desktop evaluation based on project constraints, not a fresh live benchmark. Verify current official documentation, license terms, maintenance status, model IDs and Raspberry Pi performance before implementing a future phase.

| Candidate | How it works | Potential strengths | Concerns to verify |
| --- | --- | --- | --- |
| **openWakeWord** (current candidate) | Small ONNX models with audio feature extraction, designed for lightweight always-on detection; supports custom wake-word training workflows | Open-source project; small CPU/RAM footprint compared with full speech models; runs offline; no per-request cloud cost; good fit for an explicit future Pi microphone service | Verify current license and model licenses, maintenance activity, Raspberry Pi CPU/latency, false-accept/false-reject rates, microphone/ALSA compatibility, custom-model training effort and whether extra audio/ONNX dependencies are acceptable on the Pi |
| **Porcupine (Picovoice)** | Commercial lightweight wake-word engine with free/personal tiers and custom keywords | Mature, low-resource, cross-platform; easy keyword configuration | Requires an AccessKey and account; free-tier terms, commercial-use restrictions, vendor dependency, offline/telemetry behavior and pricing must be checked against current official terms; adds a non-zero-cost path if limits change |
| **Mycroft Precise** | Older open-source neural wake-word listener | Open-source, simple concept | Maintenance/project status, Python compatibility, Raspberry Pi performance and model quality need current verification; less clear long-term support |
| **Vosk / full speech recognition** | Continuous offline ASR then keyword matching | Flexible vocabulary, no custom wake-word model needed for every phrase | Much heavier CPU/RAM and power draw for always-on Pi use; more complex streaming/audio handling; unnecessary for a single wake word |
| **Whisper or cloud STT polling** | Stream audio to a speech model continuously | Existing speech providers are already integrated for push-to-talk | Not suitable for always-on wake word on the Pi: continuous audio upload is a privacy/cost/network problem, and local Whisper inference is too heavy for the target i5/16 GB laptop-class planning and especially the Pi; do not use this as a wake-word runtime |

The target Raspberry Pi is constrained (do not plan local large-model inference). A wake-word engine must stay small, local, offline and low-power, with an explicit microphone permission and visible listening indicator.

## Why browser or mobile background listening is not assumed

A wake-word feature cannot rely on leaving the dashboard open in a browser tab or on a phone:

- Browsers suspend or throttle background tabs, and microphone capture generally requires a visible user gesture/secure context; background listening is not reliable across desktop browsers.
- Mobile browsers/OSes restrict persistent background microphone access and may stop capture when the tab is backgrounded, the screen locks or the app is not foregrounded.
- Audio capture would still need to be processed by a backend service or an installed app, not by the dashboard alone.

A real wake-word feature therefore needs either a **native/installed application** with explicit OS microphone permission, or a **dedicated microphone capture service** on the Pi (for example an explicit opt-in local audio listener using a Pi-attached microphone). That service must be separately approved and must show a clear listening indicator. It must not send audio to a cloud provider without separate consent, and it must not be silently enabled by configuration.

## Extension point

`backend/app/wake_word.py` defines the minimal contract for a future local detector:

- `WakeWordEvent(keyword, confidence, detected_at)` — activation event returned by a detector.
- `WakeWordDetector` protocol with `status()`, `start()`, `stop()` and `poll()`.
- `DeferredWakeWordDetector` — Phase 8 placeholder; reports deferred status, returns no events and never opens audio.
- `build_wake_word_detector(settings)` — factory currently returning the deferred placeholder regardless of `ATHENA_WAKE_WORD_ENABLED`.

A future implementation must keep this boundary: status metadata must be safe for monitoring, audio capture must be explicit and local, and wake-word detection must not independently authorize dangerous tools or external actions. Detections are only an activation signal for the existing authenticated conversation flow; tool approval tiers and privacy rules still apply.

## Future evaluation criteria before enabling runtime

Before a future phase implements a detector, collect real Pi-side evidence for each candidate:

1. **Resources:** idle and active CPU, memory, power/thermal impact and model size on the actual Pi.
2. **Accuracy:** wake-word recall and false-accept rate across quiet/noisy rooms, distance and microphone types; false accepts per hour over a long idle run.
3. **Latency:** time from spoken wake word to activation, and time to release audio resources.
4. **Licensing and cost:** current open-source/commercial terms, model licenses, account/API-key requirements and zero-cost viability.
5. **Privacy/offline behavior:** confirm all audio processing is local, no telemetry/network calls, no recording retention, and clear indicator/stop controls.
6. **Hardware integration:** verify the Pi microphone/ALSA setup, permissions for the `athena` service user, and behavior when no microphone is present.
7. **Failure behavior:** missing microphone, busy device, audio service restart and disabled configuration must report unavailable/deferred honestly rather than pretending to listen.

No Pi hardware benchmarks were run in Phase 8 because Pi/SSH/microphone access was not available; all runtime claims must be based on measured Pi-side results, not assumptions.
