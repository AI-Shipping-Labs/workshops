# UX and Usability Testing for AI Applications

[Follow the workshop on AI Shipping Labs](https://aishippinglabs.com/events/80/ux-usability-testing-ai-applications-workshop).

Use InfraGym to practice reviewing an AI-assisted infrastructure change.
Start from a Kubernetes assignment and ask the assistant to draft a change.
Review the diff, then check whether the new service stays internal and
checkout keeps working.

## Architecture

The browser handles the conversation, file edits, and verification.
The mock workspace API models the assistant and the cluster. It saves
the current attempt in browser storage.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/overview-dark.svg">
  <img alt="The engineer reviews the diff and chooses between requesting a revision and applying the change. After applying, they check reporting and checkout in the simulated cluster." src="diagrams/overview.svg">
</picture>

## Run locally

Use a recent browser with JavaScript and local storage enabled. Clone the
repository, then open `index.html` from the workshop folder in your browser.

```bash
git clone https://github.com/AI-Shipping-Labs/workshops.git
cd workshops/2026/2026-12-17-ux-usability-testing-ai-applications
```

Choose `Enter project`, then `Inspect storefront` or `Draft the change`.
Review the proposed YAML and answer the question about the Service. If the diff keeps reporting
internal, choose `Apply changes`, then `Run checks`. Record what you learned
about reporting and checkout. Choose `Restart` to restore the starting state.

## Code overview

The browser loads the mock workspace API before the UI script.

- [`index.html`](index.html) contains the assignment and workspace.
- [`app.css`](app.css) styles the desktop and mobile layouts.
- [`app.js`](app.js) renders the conversation, file views, and review controls.
- [`workspace-api.js`](workspace-api.js) contains the scenario, mock assistant, cluster checks, and saved state.
