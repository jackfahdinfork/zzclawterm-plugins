# ZzClawTerm Extension Store v2

This repository contains the official v2 extension catalog, reviewed candidates and signing tooling. The Rust SDK, component runtime, native helper registry and package inspector live in ZzClawTerm. `tooling/v2` and `public/v2/plugins.json` are authoritative; old v1 records and tooling are inactive and are not converted automatically.

## Layout

```text
extensions-v2/<id>/listing.json
extensions-v2/<id>/submissions/<version>.json
trust/publishers/<publisher>.json
trust/revoked.json
public/v2/plugins.json
tooling/v2/
```

A listing contains `id`, `name`, `description`, `publisher`, and `releases`. Releases contain `version`, `host_version`, `api_version`, `capabilities`, and `artifact`. The artifact describes the exact ZIP bytes: HTTPS URL, SHA-256, size and detached Minisign signature. IDs use lowercase letters, numbers, underscores and hyphens; dots are not permitted. `zzclawterm-native-` is reserved for application-owned helpers.

```sh
npm ci --ignore-scripts
npm test
npm run catalog
npm run validate
ZZCLAWTERM_PLUGIN_CLI=/path/to/zzclawterm-plugin-tool ZZCLAWTERM_EXTENSION_PUBLIC_KEY=... npm run validate -- --packages
```

`--packages` checks the generated catalog with the Rust parser, downloads bounded archives, verifies signatures with Minisign, and compares inspected manifests. Inspection compiles and validates the component interface without calling guest exports. Set `ZZCLAWTERM_TEST_CATALOG_OUTPUT` during tests to export a nonempty interoperability fixture; the same tests invoke the Rust parser when `ZZCLAWTERM_PLUGIN_CLI` is set.

## Publication

The protected `plugin-signing` environment requires a Minisign private key in `ZZCLAWTERM_STORE_SIGNING_KEY` and the corresponding raw public key in repository variable `ZZCLAWTERM_EXTENSION_PUBLIC_KEY`. `ZZCLAWTERM_VALIDATOR_REF` must be a reviewed 40-character ZzClawTerm commit. Build clients with the same `ZZCLAWTERM_EXTENSION_PUBLIC_KEY`. The default client key is empty and store installation fails closed until configured. Native components use a separate application signing key.

The workflow checks out only the reviewed inspector revision, downloads the already-reviewed candidate, signs its exact bytes, uploads immutable assets and opens a catalog PR. It never compiles candidate source or executes guest code. The ZIP digest does not change after signing. No illustrative candidate or unsigned example is published in the catalog.

See CONTRIBUTING.md for records and SECURITY.md for trust and revocation boundaries.

## Official native components

The independent Rust workspace in [native/](native/README.md) owns Android, RDP, VNC, SPICE, Browser, MTP and X11 helpers, their shared IPC contract and native release tooling. Its signed GitHub Releases indexes are separate from the Wasm extension catalog.
