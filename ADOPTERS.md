# Adopters

This page lists implementations of the geospatial MCP standard. The bar for
listing is objective: a published **conformance manifest** that the standard's
own checker scores at **MAPPED** or higher
(`python3 conformance/check_manifest.py path/to/your.manifest.json`), against a
named pinned revision of this repo.

| Implementation | Level | Profiles | Manifest | Notes |
|---|---|---|---|---|
| **Honua** (`honua-server` `/mcp`) | FULL | base | [`conformance/manifests/honua.manifest.json`](conformance/manifests/honua.manifest.json) | Reference implementation (see [CONFORMANCE.md](CONFORMANCE.md)). Vendors these schemas byte-for-byte and enforces byte-identity in CI. Declares `base` only (does not declare the opt-in `eo-gpu` profile). |

## Reference skills corpus

The Apache-2.0 [`skills` corpus](skills/catalog.json) is the reference
client-side judgment layer for this standard. It uses bare taxonomy operation
names so any conformant implementation can adopt it. The catalog's
[`live-surface` contract](skills/contracts/live-surface.json) identifies every
tool-shape assumption made by a skill; adopters should evaluate those
assertions against their live advertised schemas, not only vendored docs.

Honua is the first implementation targeted by that downstream live-schema
check. Historical cold-evaluation run outputs are not committed in this
repository; adopters validate the live-surface contract against their own
advertised MCP schemas.

## An open invitation

The geospatial MCP standard is not a Honua-only interface. If you build an MCP
surface for geospatial operator workflows, you are invited to implement this
vocabulary and list yourself here. The conformance suite in this repository is
the bar and the on-ramp — it needs no live server, no API tokens, and no Honua
software:

1. Emit a manifest from your `tools/list` and `resources/templates/list`
   advertisement, conforming to
   [`spec/schemas/conformance/manifest.schema.json`](spec/schemas/conformance/manifest.schema.json).
   Declare the active profiles you support (`base`, and `eo-gpu` if you offer
   Earth Observation async GPU packs). The unshipped `mutation` and `analysis`
   profiles have been withdrawn.
2. Write your tool inputs as [fixtures](conformance/fixtures/README.md#envelope) and
   validate them against the published [JSON Schemas](spec/schemas/):

   ```sh
   pip install -r conformance/requirements.txt
   python3 conformance/fixtures/validate.py --strict path/to/your/fixtures
   ```

3. Score your manifest with
   [`conformance/check_manifest.py`](conformance/check_manifest.py). Reaching
   **MAPPED** means you invent no vocabulary; **FULL** means you cover every
   standard tool and resource family the index marks `implemented` for the
   profiles you declare.

Open an issue requesting your adopter listing, with a link to your manifest and
checker result. A maintainer updates this page and any bundled manifest; outside
pull requests are closed under [CONTRIBUTING.md](CONTRIBUTING.md). Reaching FULL
here readies you for the downstream
scenario rubric in [`spec/conformance.md`](spec/conformance.md); it does not by
itself certify live-behavior conformance, which a scenario harness scores
separately.
