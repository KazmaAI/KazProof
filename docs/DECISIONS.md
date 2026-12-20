# Decision record

States are owner-confirmed, initial design, proposed or pending. An initial design is a reversible working choice. Document a change with decision ID, date, actor, context, outcome, affected tasks, migration and the superseded ID. Preserve old entries. Cite the actual authorization for any release decision.

## D001 · Identity and purpose · owner-confirmed

KazProof is the independent product name. Build a portable documentation verification engine for both code-backed and document-only collections, with incremental observation, bilingual support and short and detailed reports. Existing work should be reusable without forced re-audit. Applies to all stages.

## D002 · Visibility and data · initial design

Use a private repository during planning. Keep external audit archives private and out of source control. Only explicitly approved examples may later be shared. Use synthetic equivalents for all reproducible tests. No credentials, live installs, paid services or production changes are needed. Applies to S00, S02, S09 and S12.

## D003 · First implementation · initial design

Use a Python 3.11+ library with a thin CLI, SQLite, a content store and TOML configuration. Prefer standard-library primitives for the first milestone. Add optional parsers or rendering libraries through versioned interfaces with dependency review. Revisit only after measuring scale, packaging and localization. Applies to S01–S11.

## D004 · Quality and trust · initial design

Preserve immutable history, lineage and scope. Keep evidence freshness independent of verdict. Record uncertainty. Use an advisory observer while resolving findings. Require independent verification for closure and approval for promotion. Treat old conclusions as attributed evidence until confirmed. Applies to S02–S10.

## D005 · Delivery order · initial design

Prioritize a deterministic end-to-end observer on imported and hand-authored records. Follow with new extraction, richer audits, reports, remediation, assistance, integrations and large collections. This makes change detection testable before scaling semantic work. Applies to S01–S12. An early release candidate still needs the S12 controls.

## D006 · Collaboration · initial design

Version a single work order and per-task event histories inside Git. Record work commits before their receipts. Use full-history merges and review branch state on arrival. The tracker is a contributor tool and is not the product's findings database. Applies to S00 onward.

## D007 · Reuse the local audit engine · initial design

S01-01 includes the owner's requested portable extraction of existing audit code. Keep the legacy ID formula, grouping, ledger checks, line-impact analysis, page review and numeric comparisons executable on fictional inputs. Drop installation-specific paths, pins, release rules, source discovery and writes. The [preview contract](PREVIEW.md) is deliberately narrower than the planned persistent engine. Preserve compatibility tests as S01–S04 add project configuration, native identities, storage and snapshots. No changes to the original archive or its historical decisions.

## Pending owner choices

| ID | Must resolve before | Decision | Safe default meanwhile |
| --- | --- | --- | --- |
| P01 | Any public distribution | License, ownership notices, stewardship, name clearance and distribution channels | Private, no license grant or external reservations |
| P02 | Real archive replay or sharing | Approved input scope, evidence access, redaction and selected examples | Synthetic fixtures only |
| P03 | Provider evaluation involving external data | Models, allowed fields, retention and cost limits | Offline stubs and no spend |
| P04 | Installing external integrations | Target repositories, permissions, publication mode and thresholds | Local advisory output |
| P05 | Operating a service | Hosting, identity, tenant boundaries, residency, retention and support | Single-user local mode |
| P06 | Each public release | Exact revision, artifact digests, public examples, rollback owner and release authorization | Hold distribution |

Resolve a pending item with a new decision. Earlier tasks remain available whenever they can proceed under the documented default.
