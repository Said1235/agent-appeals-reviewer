# AUDIT_SOURCE_DEPLOYMENT_MATCH

**Result: UNVERIFIED.**

| Evidence looked for | Found |
|---|---|
| Deployment address / tx hash / receipt for this contract | none |
| Deployed code or schema from a network | none (no network access) |
| Build artifacts / compiler metadata | the contract is interpreted Python; the only binding to execution is the 2-line header (`# v0.4.0` + runner hash) and the file bytes |
| Source hash of the audited file | `42c4d0f3ec32480f85b929b3c7304b3fffe4ffc2c3fb8d10263b123edb2a0d29` |

- The only deployment the user has reported is of the **original ModerationAppeals v1.0** (sha256 `d1665545…86cc`), a *different* program. It must not be taken as evidence for this source.
- No claim is made that any deployed contract equals the audited source.
- **How to establish a match later** (⚑ commands not verified against an installed CLI): deploy exactly this file (check `sha256sum` first), read back the deployed code with the CLI (`genlayer code <address>`) or the explorer, and compare byte-for-byte/hash with the value above; also confirm `genlayer schema <address>` lists 17 methods and that the receipt's execution result — not only its status — is success.
- Security of the **source** (this audit) and security of any **deployed system** are different questions; the second is unassessed.
