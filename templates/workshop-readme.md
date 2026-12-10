# Workshop README template

Copy the workshop README below into the dated code folder. Use the actual
workshop title, verified AI Shipping Labs event or tutorial URL, and commands
that work from that folder. Link to the corresponding event for playback.
Replace every placeholder and remove optional sections that do not apply.

Generate architecture figures with [diagram-creator](https://github.com/alexeygrigorev/diagram-creator).
Keep the JSON source and light and dark SVGs together under `diagrams/`.
Use the SVG description as alt text and inspect both renders before publishing.

## Workshop folder README

```markdown
# <Workshop title>

[Follow the workshop on AI Shipping Labs](<Verified event or tutorial URL>).

<One short paragraph describing what the reader will build and what it does.>

## Architecture

<Explain the relationship the diagram shows.>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/overview-dark.svg">
  <img alt="<SVG description>" src="diagrams/overview.svg">
</picture>

## Prerequisites

- <Runtime and package manager versions>
- <Accounts or optional dependencies, if any>

## Run locally

<Commands to install and run from this directory, plus the expected result.>

## Code overview

- <Link to each important file and explain its role.>

## Tests and benchmarks

<Verified commands and measured results, if the workshop includes them.>
```

## Repository index entry

Add a dated entry to the root `README.md` in chronological order:

```markdown
## [<Workshop title>](<Dated code folder>)

<Month D, YYYY> · [Workshop page](<Verified event or tutorial URL>)

<Two or three sentences about the project and what is covered.>

Tech: <Stack separated by middle dots>
```
