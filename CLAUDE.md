# macspikes

A sandbox for spikes and experiments related to macOS — including work on
open source projects such as [apple/container](https://github.com/apple/container).

## Purpose

- Throwaway spikes, prototypes, and investigations.
- Code here is exploratory. It is not expected to be production quality,
  stable, or maintained.

## Public visibility

**This repository is public. Assume everything in it is visible to anyone.**

- Do not commit anything sensitive: no credentials, tokens, API keys, private
  keys, `.env` files, personal data, or internal/confidential information.
- Do not commit unreported security vulnerability details. If a spike turns up
  a security issue in another project, report it to that project privately
  first; keep specifics out of this repo until they are public.

## Running experiments

- macOS experiments run via **GitHub Actions macOS runners** (workflows in
  `.github/workflows/`).
- Keep experiments self-contained so a runner can set up, run, and tear down
  without manual steps.
