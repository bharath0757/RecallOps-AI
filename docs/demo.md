# Demo walkthrough

Use synthetic data and visibly show the provider mode. A demo simulator must never be presented as a live Hindsight connection.

## 90-second story

1. Open an empty workspace. Explain the on-call engineer's recurring problem: finding what actually worked on a previous incident.
2. In demo mode load the synthetic workspace. In Hindsight mode explicitly import it with `scripts/setup_hindsight.py --import-demo` beforehand and show the successful live memory connection check.
3. Open **Comparison lab**, select **Checkout timeouts after replica scaling**, and run the comparison. Both sides use the same planner and input. The enhanced branch can recall the historical billing connection-pool issue and the unsuccessful worker restart.
4. Open the checkout incident. Investigate, inspect the recalled evidence and reflection, then explain that the cause remains a hypothesis until verified.
5. Record a synthetic verified root cause: aggregate replica connection pools exceeded the shared budget. Record a reviewed resolution: reduce per-replica pool size and verify behavior in staging. Include the failed restart attempt.
6. Open Memory Explorer. Show the new outcome and its `synced` state for Hindsight, or `local` for the simulator.
7. Create a new related incident and investigate. Demonstrate recall of the newly recorded experience. Refresh the browser to show persistence.

Conclude with actual evidence: persistent outcomes, recall provenance and engineer feedback. Do not claim measured accuracy improvements or minutes saved from the demo timings.

## Recording

Capture the real running application with an ordinary screen recorder. Keep the mode badge, evidence and successful sync visible. Hide API keys. If live providers are unavailable, label the recording as an offline simulation and record a live Hindsight segment once connected. No demo video is included in this implementation.
