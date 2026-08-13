# Privacy, Security, and Data Publication Policy

This bundle follows an aggregate-only publication policy.

## Excluded

- names, email addresses, contact details, and account identifiers
- absolute local paths, usernames, home directories, hostnames, and IP addresses
- credentials, access tokens, API keys, private keys, cookies, and environment-variable dumps
- git authentication material and private remote metadata
- raw logs, commands, process lists, timestamps, environment snapshots, and dependency lock fingerprints
- raw or held-out images, masks, Blender scenes, meshes, textures, checkpoints, point clouds, and rendered predictions
- artifact manifests containing local hashes or machine-specific provenance
- dataset-derived figures whose redistribution terms are not established

## Included

- public upstream repository URLs and commit identifiers
- aggregate metrics and categorical terminal outcomes
- non-identifying method profiles and nominal training budgets
- scientific limitations and failure categories

Public commit identifiers are software-version references, not secrets. They are included to make the method definitions auditable.

## Verification

The validator rejects:

- unexpected files, symlinks, binary files, or oversized files
- absolute POSIX, macOS, or Windows user paths
- common access-token, cloud-key, and private-key patterns
- email addresses and IPv4 literals
- forbidden CSV columns such as paths, hashes, timestamps, hostnames, environment records, and commands
- row-count or terminal-outcome totals that do not match the sanitized contract

Automated scanning reduces risk but does not establish dataset redistribution rights. A human review of staged files is still required before every push.
