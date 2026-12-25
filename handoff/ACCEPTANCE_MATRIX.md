# Acceptance matrix

Every requirement of the [plan](../docs/PLAN.md), the [design](../docs/DESIGN.md), the [quality checks](../docs/QUALITY.md) and the [register](../work/ROADMAP.md) with its place in the code, its tests, its evidence and its limits. The builder wrote this page. **No row is an independent acceptance.**

| Status | Meaning |
| --- | --- |
| `IMPLEMENTED_AND_TESTED` | Built, with automated tests and negative controls that run with the whole suite |
| `IMPLEMENTED_AWAITING_INDEPENDENT_REVIEW` | Built and tested, and the requirement itself asks for the judgement of somebody who did not build it |
| `PARTIAL` | A part is missing or was never tried under real conditions. The last column says which |
| `BLOCKED` | Needs a decision or an action that the builder may not take |
| `NOT_IMPLEMENTED` | Does not exist |

Code lies below `src/kazproof/` unless the path begins with `tools`, `examples` or `docs`. Tests lie below `tests/`. `python -B tools/run_tests.py test_x` runs one of them. `tests/test_matrix.py` checks that every task, file and test named here exists and that the totals are right.

## Totals

| Status | Register | Plan | Design | Quality | All |
| --- | ---: | ---: | ---: | ---: | ---: |
| `IMPLEMENTED_AND_TESTED` | 69 | 35 | 35 | 28 | 167 |
| `IMPLEMENTED_AWAITING_INDEPENDENT_REVIEW` | 0 | 1 | 0 | 4 | 5 |
| `PARTIAL` | 0 | 2 | 1 | 1 | 4 |
| `BLOCKED` | 15 | 0 | 0 | 5 | 20 |
| `NOT_IMPLEMENTED` | 0 | 0 | 1 | 0 | 1 |

## Register

| Task | Status | Code | Tests | Evidence | What is limited or open |
| --- | --- | --- | --- | --- | --- |
| S00-01 | `IMPLEMENTED_AND_TESTED` | `tools/work.py`, `docs/PLAN.md`, `docs/DESIGN.md` | `test_work` | [history](../work/events/S00-01.jsonl) | - |
| S01-01 | `IMPLEMENTED_AND_TESTED` | `interfaces/cli.py`, `interfaces/commands.py` | `test_cli`, `test_audit`, `test_packing` | [S01](../evidence/S01.md) | - |
| S01-02 | `IMPLEMENTED_AND_TESTED` | `project.py`, `permissions.py`, `app/workspace.py` | `test_project`, `test_permissions` | [S01](../evidence/S01.md) | - |
| S01-03 | `IMPLEMENTED_AND_TESTED` | `domain/records.py`, `domain/wire.py`, `domain/scope.py` | `test_records` | [S01](../evidence/S01.md) | - |
| S01-04 | `IMPLEMENTED_AND_TESTED` | `storage/store.py`, `storage/database.py`, `storage/blobs.py`, `storage/recovery.py` | `test_storage`, `test_operations` | [S01](../evidence/S01.md), [S11](../evidence/S11.md) | A loss of power was not simulated |
| S01-05 | `IMPLEMENTED_AND_TESTED` | `tools/release.py`, `tools/run_tests.py` | `test_packing`, `test_layers`, `test_syntax` | [S01](../evidence/S01.md) | No type checker was run |
| S01-06 | `BLOCKED` | - | - | - | Independent acceptance of S01 |
| S02-01 | `IMPLEMENTED_AND_TESTED` | `sources/files.py`, `sources/git.py`, `sources/manifest.py`, `sources/select.py` | `test_sources` | [S02](../evidence/S02.md) | - |
| S02-02 | `IMPLEMENTED_AND_TESTED` | `sources/audit.py`, `sources/archive.py`, `app/importing.py` | `test_import.ReconciliationTests`, `test_import.RejectionTests` | [S02](../evidence/S02.md) | Reads the documented layout. Other layouts need a conversion |
| S02-03 | `IMPLEMENTED_AND_TESTED` | `app/importing.py`, `sources/archive.py` | `test_import.ResumeTests`, `test_import.ExportTests`, `test_scale.ImportTests` | [S02](../evidence/S02.md) | An imported workspace shows the importer as author |
| S02-04 | `IMPLEMENTED_AND_TESTED` | `evidence/authored.py`, `app/authoring.py` | `test_authoring` | [S02](../evidence/S02.md) | - |
| S02-05 | `IMPLEMENTED_AND_TESTED` | `docs/WALKTHROUGH.md` | `test_walkthrough`, `test_import` | [S02](../evidence/S02.md) | The private archive of the owner was not used |
| S02-06 | `BLOCKED` | - | - | - | Independent acceptance of S02 |
| S03-01 | `IMPLEMENTED_AND_TESTED` | `evidence/resolve.py`, `extract/regions.py`, `extract/align.py`, `extract/python.py`, `extract/structured.py` | `test_resolve`, `test_extract` | [S03](../evidence/S03.md) | Symbols only in Python. Other code by key, lines or quote |
| S03-02 | `IMPLEMENTED_AND_TESTED` | `evidence/authority.py`, `evidence/assess.py`, `domain/scope.py` | `test_decisions` | [S03](../evidence/S03.md) | - |
| S03-03 | `IMPLEMENTED_AND_TESTED` | `observe/graph.py`, `evidence/links.py` | `test_graph` | [S03](../evidence/S03.md) | - |
| S03-04 | `IMPLEMENTED_AND_TESTED` | `observe/baseline.py`, `app/baselines.py` | `test_baseline`, `test_approving` | [S03](../evidence/S03.md) | - |
| S03-05 | `IMPLEMENTED_AND_TESTED` | `app/baselines.py`, `storage/recovery.py` | `test_baseline`, `test_storage.RecoveryTests` | [S03](../evidence/S03.md) | - |
| S03-06 | `BLOCKED` | - | - | - | Independent acceptance of S03 |
| S04-01 | `IMPLEMENTED_AND_TESTED` | `observe/changes.py`, `observe/affected.py` | `test_changes` | [S04](../evidence/S04.md) | - |
| S04-02 | `IMPLEMENTED_AND_TESTED` | `observe/impact.py`, `observe/graph.py`, `app/observing.py` | `test_observe.NoiseTests`, `test_graph` | [S04](../evidence/S04.md) | - |
| S04-03 | `IMPLEMENTED_AND_TESTED` | `app/observing.py`, `app/auditing.py`, `app/following.py` | `test_observe`, `test_replay` | [S04](../evidence/S04.md) | - |
| S04-04 | `IMPLEMENTED_AND_TESTED` | `docs/WALKTHROUGH.md`, `examples/sample-help` | `test_walkthrough.WalkthroughTests.test_product_change` | [S04](../evidence/S04.md) | - |
| S04-05 | `IMPLEMENTED_AND_TESTED` | `tools/replay.py` | `test_observe.OracleTests`, `test_replay`, `test_reference` | [S04](../evidence/S04.md) | - |
| S04-06 | `BLOCKED` | - | - | - | Independent acceptance of S04 |
| S05-01 | `IMPLEMENTED_AND_TESTED` | `extract/markdown.py`, `extract/html.py`, `extract/documents.py`, `extract/structured.py` | `test_documents`, `test_extract` | [S05](../evidence/S05.md) | - |
| S05-02 | `IMPLEMENTED_AND_TESTED` | `extract/statements.py`, `app/extracting.py` | `test_statements`, `test_extracting` | [S05](../evidence/S05.md) | Rules for English and Arabic. Other languages wait for a person |
| S05-03 | `IMPLEMENTED_AND_TESTED` | `compare/matching.py`, `compare/documents.py`, `app/comparing.py` | `test_compare_documents`, `test_comparing` | [S05](../evidence/S05.md) | A paraphrase without a common word is not matched |
| S05-04 | `IMPLEMENTED_AND_TESTED` | `extract/quantities.py`, `compare/values.py`, `compare/figures.py` | `test_figures`, `test_extract.QuantityTests` | [S05](../evidence/S05.md) | Whether a sample was fair is not judged |
| S05-05 | `IMPLEMENTED_AND_TESTED` | `examples/policy-change` | `test_walkthrough.WalkthroughTests.test_policy_change_needs_no_other_program` | [S05](../evidence/S05.md) | - |
| S05-06 | `BLOCKED` | - | - | - | Independent acceptance of S05 |
| S06-01 | `IMPLEMENTED_AND_TESTED` | `extract/interface.py`, `extract/flow.py`, `extract/commands.py`, `compare/usage.py` | `test_interface`, `test_usage`, `test_linking` | [S06](../evidence/S06.md), [S12](../evidence/S12.md) | Commands only of Python programs with argparse |
| S06-02 | `IMPLEMENTED_AND_TESTED` | `evidence/inventory.py`, `app/surface.py`, `evidence/receipts.py` | `test_inventory` | [S06](../evidence/S06.md) | - |
| S06-03 | `IMPLEMENTED_AND_TESTED` | `evidence/site.py`, `compare/published.py`, `extract/css.py`, `sources/routes.py`, `app/sites.py` | `test_site`, `test_publishing`, `test_style` | [S06](../evidence/S06.md) | Text that scripts write is not seen |
| S06-04 | `IMPLEMENTED_AND_TESTED` | `evidence/translation.py`, `compare/translated.py`, `compare/catalogs.py`, `app/translations.py` | `test_translated`, `test_catalogs`, `test_multilingual` | [S06](../evidence/S06.md) | Vocabulary and labels have one author. An Arabic speaker should review them |
| S06-05 | `IMPLEMENTED_AND_TESTED` | `sources/fetch.py`, `sources/live.py`, `sources/robots.py`, `sources/address.py` | `test_live`, `test_permissions` | [S06](../evidence/S06.md) | Only invented sites were read |
| S06-06 | `IMPLEMENTED_AND_TESTED` | `examples/one-release` | `test_release`, `test_unread` | [S06](../evidence/S06.md) | - |
| S06-07 | `BLOCKED` | - | - | - | Independent acceptance of S06 |
| S07-01 | `IMPLEMENTED_AND_TESTED` | `report/view.py`, `app/projecting.py`, `report/machine.py` | `test_report` | [S07](../evidence/S07.md) | - |
| S07-02 | `IMPLEMENTED_AND_TESTED` | `report/compose.py`, `report/html.py`, `report/markdown.py`, `report/texts.py` | `test_pages` | [S07](../evidence/S07.md) | Reasons of rules stay English in Arabic reports if they are not in the catalog |
| S07-03 | `IMPLEMENTED_AND_TESTED` | `report/share.py`, `report/pdf.py`, `report/xlsx.py`, `report/sarif.py` | `test_share`, `test_paper`, `test_sheets` | [S07](../evidence/S07.md) | The PDF has no tags for screen readers. SARIF was not held against the official schema |
| S07-04 | `IMPLEMENTED_AND_TESTED` | `app/reporting.py` | `test_parity` | [S07](../evidence/S07.md) | - |
| S07-05 | `BLOCKED` | - | - | - | Independent acceptance of S07 |
| S08-01 | `IMPLEMENTED_AND_TESTED` | `review/causes.py`, `app/grouping.py` | `test_grouping` | [S08](../evidence/S08.md) | - |
| S08-02 | `IMPLEMENTED_AND_TESTED` | `review/patch.py`, `review/rewrite.py`, `app/fixing.py`, `evidence/reference.py`, `review/generated.py` | `test_fixing`, `test_referencing` | [S08](../evidence/S08.md) | A rule rewrites only a sentence with one number in digits |
| S08-03 | `IMPLEMENTED_AND_TESTED` | `app/verifying.py`, `app/proving.py` | `test_verifying`, `test_proving` | [S08](../evidence/S08.md) | Names are given by the operator and not proven |
| S08-04 | `IMPLEMENTED_AND_TESTED` | `app/baselines.py` | `test_approving` | [S08](../evidence/S08.md) | - |
| S08-05 | `IMPLEMENTED_AND_TESTED` | `examples/backlog`, `docs/BACKLOG.md` | `test_backlog`, `test_closing`, `test_walkthrough.WalkthroughTests.test_backlog` | [S08](../evidence/S08.md) | - |
| S08-06 | `BLOCKED` | - | - | - | Independent acceptance of S08 |
| S09-01 | `IMPLEMENTED_AND_TESTED` | `assist/contract.py`, `assist/budget.py`, `assist/redact.py`, `assist/remote.py` | `test_assist`, `test_remote`, `test_permissions.AssistanceTests` | [S09](../evidence/S09.md) | No real provider was asked |
| S09-02 | `IMPLEMENTED_AND_TESTED` | `app/assisting.py`, `assist/checks.py`, `assist/tasks.py` | `test_assisting`, `test_checks` | [S09](../evidence/S09.md) | Tried with invented models |
| S09-03 | `IMPLEMENTED_AND_TESTED` | `assist/trial.py`, `app/trialing.py` | `test_trial` | [S09](../evidence/S09.md) | The way works. It says nothing about any model |
| S09-04 | `IMPLEMENTED_AND_TESTED` | `execute/place.py`, `execute/bundle.py`, `execute/examples.py`, `app/executing.py` | `test_isolation`, `test_executing` | [S09](../evidence/S09.md) | Only Linux examples, in Docker or bwrap |
| S09-05 | `IMPLEMENTED_AND_TESTED` | `examples/assisted`, `docs/ASSISTANCE.md` | `test_assistance` | [S09](../evidence/S09.md) | - |
| S09-06 | `BLOCKED` | - | - | - | Decision P03 of the owner, labels by independent people and an approved provider |
| S09-07 | `BLOCKED` | - | - | - | Independent acceptance of S09 |
| S10-01 | `IMPLEMENTED_AND_TESTED` | `interfaces/agent.py`, `app/upcoming.py`, `app/skill` | `test_agent`, `test_skill`, `test_upcoming` | [S10](../evidence/S10.md) | Tried with an own client only |
| S10-02 | `IMPLEMENTED_AND_TESTED` | `app/changing.py`, `report/change.py` | `test_changing`, `test_checks_integration` | [S10](../evidence/S10.md) | The workflow never ran on a service |
| S10-03 | `IMPLEMENTED_AND_TESTED` | `app/gating.py` | `test_gating` | [S10](../evidence/S10.md) | - |
| S10-04 | `IMPLEMENTED_AND_TESTED` | `app/upcoming.py`, `app/changing.py`, `examples/change-checks` | `test_checks_integration`, `test_agent.ProjectTests` | [S10](../evidence/S10.md) | - |
| S10-05 | `BLOCKED` | - | - | - | Independent acceptance of S10 |
| S11-01 | `IMPLEMENTED_AND_TESTED` | `extract/pdf.py`, `extract/office.py`, `extract/scans.py`, `extract/api.py`, `extract/transcript.py` | `test_pdf_reader`, `test_pdf_journey`, `test_layout`, `test_office`, `test_word_reader`, `test_sheet_reader`, `test_slide_reader`, `test_recognition`, `test_api`, `test_transcript`, `test_rich` | [S11](../evidence/S11.md) | See the limits of each format on the evidence page |
| S11-02 | `IMPLEMENTED_AND_TESTED` | `sources/connector.py`, `sources/feed.py`, `storage/feeds.py`, `storage/withheld.py`, `sources/conformance.py` | `test_feed`, `test_connecting`, `test_conformance`, `test_withheld` | [S11](../evidence/S11.md) | No real system was connected |
| S11-03 | `IMPLEMENTED_AND_TESTED` | `app/viewing.py`, `app/inbox.py`, `app/dashboard.py`, `report/board.py` | `test_viewing`, `test_inbox`, `test_dashboard` | [S11](../evidence/S11.md) | The dashboard only reads. There is no service |
| S11-04 | `IMPLEMENTED_AND_TESTED` | `tools/scale.py` | `test_scale`, `test_compare_documents.SearchTests`, `test_compare_documents.SeriesTests` | [S11](../evidence/S11.md), [report](PERFORMANCE_REPORT.md) | One computer, made-up collections |
| S11-05 | `IMPLEMENTED_AND_TESTED` | `docs/OPERATIONS.md`, `storage/recovery.py` | `test_operations`, `test_walkthrough.WalkthroughTests.test_operations` | [S11](../evidence/S11.md) | One computer and one writer |
| S11-06 | `BLOCKED` | - | - | - | Independent acceptance of S11 |
| S11-07 | `IMPLEMENTED_AND_TESTED` | `app/workspace.py`, `permissions.py` | `test_elsewhere` | [S11](../evidence/S11.md) | - |
| S12-01 | `IMPLEMENTED_AND_TESTED` | `examples/journey`, `docs/FIRST-STEPS.md`, `app/starting.py` | `test_starting`, `test_walkthrough.WalkthroughTests.test_first_steps` | [S12](../evidence/S12.md) | No other person has played it yet |
| S12-02 | `IMPLEMENTED_AND_TESTED` | `tools/release.py`, `tools/commands.py`, `docs/COMMANDS.md` | `test_packing`, `test_own_guides` | [S12](../evidence/S12.md), [readiness](RELEASE_READINESS.md) | The files are not signed. macOS was never tried |
| S12-03 | `BLOCKED` | - | - | - | Needs all independent acceptances and the decision of the owner |
| S12-04 | `BLOCKED` | - | - | - | Decisions P01, P04 and P06 of the owner |
| S13-01 | `IMPLEMENTED_AND_TESTED` | `interfaces/window/server.py`, `interfaces/window/jobs.py`, `interfaces/window/home.py`, `app/waiting.py` | `test_window`, `test_window_frame` | [S13](../evidence/S13.md) | Tried with Chrome and Edge on Windows. No other browser and no screen reader |
| S13-02 | `IMPLEMENTED_AND_TESTED` | `interfaces/window/actions/start.py`, `interfaces/window/needs.py`, `app/starting.py` | `test_window_start`, `test_window_needs` | [S13](../evidence/S13.md) | No program was really installed. The tests use a stand-in for `winget` |
| S13-03 | `IMPLEMENTED_AND_TESTED` | `interfaces/window/actions/results.py`, `interfaces/window/actions/review.py`, `app/overview.py`, `app/listing.py` | `test_window_results`, `test_window_review` | [S13](../evidence/S13.md) | Sentences that the program writes stay English in the Arabic window |
| S13-04 | `IMPLEMENTED_AND_TESTED` | `interfaces/window/actions/correct.py`, `interfaces/window/actions/approve.py`, `app/keeping.py` | `test_window_correct`, `test_window_approve` | [S13](../evidence/S13.md) | - |
| S13-05 | `IMPLEMENTED_AND_TESTED` | `interfaces/window/actions/reports.py`, `interfaces/window/web/pages/settings.js` | `test_window_reports` | [S13](../evidence/S13.md) | - |
| S13-06 | `IMPLEMENTED_AND_TESTED` | `interfaces/window/setup.py`, `interfaces/window/computer.py`, `interfaces/window/program.py`, `tools/setup_file.py` | `test_window_windows` | [S13](../evidence/S13.md) | Windows only. The file is not signed, so Windows warns about it |
| S13-07 | `IMPLEMENTED_AND_TESTED` | `docs/WINDOW.md`, `docs/WINDOW.ar.md`, `report/arabic.py`, `report/places.py`, `interfaces/window/web/pages/evidence.js` | `test_window_guide`, `test_window_words`, `test_window_review.WholeWayTests` | [S13](../evidence/S13.md) | The newcomers and attackers were agents of the builder. No person has used the window. Windows with one Chromium only |
| S13-08 | `BLOCKED` | - | - | - | Independent acceptance of S13 |
| S13-09 | `IMPLEMENTED_AND_TESTED` | `app/prompting.py`, `app/prompt_texts.py`, `interfaces/window/actions/agents.py`, `docs/AGENT-START.md` | `test_prompting`, `test_window_agents` | [S13](../evidence/S13.md) | A text asks and cannot force. No agent of another maker was given one |
| S13-10 | `IMPLEMENTED_AND_TESTED` | `app/judging.py`, `app/judge_queue.py`, `app/judge_run.py`, `app/judge_answers.py`, `app/judge_seen.py`, `assist/known.py`, `interfaces/window/web/pages/judge.js`, `docs/JUDGE.md` | `test_judging`, `test_judge_met`, `test_window_judge` | [S13](../evidence/S13.md) | An AI can be wrong with a true quotation. Measured with four invented collections only |
| S13-11 | `IMPLEMENTED_AND_TESTED` | `app/skills.py`, `app/earlier.py`, `interfaces/window/web/taught.js`, `docs/AGENT-ACCESS.md` | `test_skill`, `test_window_earlier`, `test_window_judge` | [S13](../evidence/S13.md) | Only Claude Code was tried with the instructions |
| S13-12 | `IMPLEMENTED_AND_TESTED` | `docs/README.md`, `tools/commands.py`, `extract/quantities.py`, `extract/languages/ar.py`, `compare/usage.py` | `test_guide_pairs`, `test_own_guides`, `test_extract`, `test_usage` | [S13](../evidence/S13.md) | A Claude agent wrote the Arabic pages. No Arabic reader has checked them |

## Plan

| ID | Requirement | Status | Code | Tests | What is limited or open |
| --- | --- | --- | --- | --- | --- |
| P1.1 | Say what changed, in which revision, for whom and from when | `IMPLEMENTED_AND_TESTED` | `observe/changes.py`, `app/observing.py` | `test_changes`, `test_observe` | - |
| P1.2 | Say which promises, procedures, examples or duties this can affect | `IMPLEMENTED_AND_TESTED` | `observe/graph.py`, `observe/impact.py` | `test_graph`, `test_linking.ChangeTests` | - |
| P1.3 | Say what holds, what conflicts and what evidence is missing | `IMPLEMENTED_AND_TESTED` | `evidence/assess.py`, `app/auditing.py` | `test_decisions`, `test_report.StatusTests` | - |
| P1.4 | Explain causes and who decides | `IMPLEMENTED_AND_TESTED` | `review/causes.py`, `app/inbox.py` | `test_grouping`, `test_inbox.OwnerTests` | The owner is a proposal |
| P1.5 | A second reviewer can reproduce the result and check every place after a correction | `IMPLEMENTED_AWAITING_INDEPENDENT_REVIEW` | `app/verifying.py`, `tools/reproduce.py` | `test_verifying`, `test_reproducible` | Nobody else has done it yet |
| P1.6 | Silence tells unchanged, unsupported, skipped, inaccessible and never inspected apart | `IMPLEMENTED_AND_TESTED` | `app/auditing.py`, `app/capture.py`, `app/projecting.py` | `test_unread`, `test_report.UnknownTests`, `test_starting.NothingTests` | - |
| P3.A | Behavior and promises: a default changes and a duty for one plan stays | `IMPLEMENTED_AND_TESTED` | `examples/retention`, `evidence/authority.py` | `test_reference.ScenarioTests`, `test_decisions.DutyVersionTests` | - |
| P3.B | Document to document without code, with dates and a due day | `IMPLEMENTED_AND_TESTED` | `examples/policy-change`, `app/comparing.py` | `test_walkthrough.WalkthroughTests.test_policy_change_needs_no_other_program`, `test_compare_documents.EditionTests` | - |
| P3.C | Translations and publishing: a lost restriction and a hidden warning | `IMPLEMENTED_AND_TESTED` | `examples/translated-help`, `examples/published-help` | `test_walkthrough.WalkthroughTests.test_translations`, `test_walkthrough.WalkthroughTests.test_published_site`, `test_style` | - |
| P3.D | Reuse of an existing audit with its IDs, history and origin | `PARTIAL` | `app/importing.py`, `examples/backlog` | `test_import`, `test_backlog`, `test_grouping.ImportedCauseTests` | Shown with made-up archives. The real one needs the authorization of the owner (P02) |
| P3.E | A new feature that no page names | `IMPLEMENTED_AND_TESTED` | `evidence/inventory.py`, `app/surface.py` | `test_inventory.NewOptionTests`, `test_inventory.ScopeTests` | - |
| P5.1 | Chosen folders, manifests, Git revisions, exported collections and stored sites. Unsupported formats and refused files are recorded | `IMPLEMENTED_AND_TESTED` | `sources/files.py`, `sources/git.py`, `sources/connector.py` | `test_sources`, `test_connecting.FolderTests` | - |
| P5.2 | Markdown, text, HTML and structured data, then API descriptions, PDF, office files and scans | `IMPLEMENTED_AND_TESTED` | `extract/documents.py`, `extract/formats.py` | `test_documents`, `test_office`, `test_pdf_journey`, `test_recognition`, `test_api` | No `.odt`. Scans need a program that the operator installs and permits |
| P5.3 | Connectors with pages, budgets, positions for a retry, deletions, visibility and a full comparison. A partial list deletes nothing | `IMPLEMENTED_AND_TESTED` | `sources/feed.py`, `storage/feeds.py` | `test_feed.PartialTests`, `test_feed.PromiseTests`, `test_feed.HiddenTests` | No connector for a real product is included |
| P5.4 | Every reader says what it can see and what is lost. PDF keeps pages and regions, a site keeps its variant | `IMPLEMENTED_AND_TESTED` | `extract/transcript.py`, `app/reading.py`, `sources/live.py` | `test_rich`, `test_transcript`, `test_live.ShownTests` | - |
| P5.5 | Split statements and keep conditions, quantifiers, negation, exclusions, modality and order | `IMPLEMENTED_AND_TESTED` | `extract/statements.py`, `compare/documents.py` | `test_statements`, `test_compare_documents.ProcedureTests` | Rules see patterns of words, not every meaning |
| P5.6 | Dates, amounts, currencies, units, versions, prices, defaults, precedence, flags, interface texts and permissions | `IMPLEMENTED_AND_TESTED` | `extract/quantities.py`, `compare/usage.py`, `extract/interface.py` | `test_extract.QuantityTests`, `test_usage`, `test_figures` | Limits such as `versions 3 and 4` or `for new customers` are only noticed if the project declares them |
| P5.7 | Prose that cannot be checked keeps a disposition | `IMPLEMENTED_AND_TESTED` | `extract/statements.py`, `app/reviewing.py` | `test_documents.AccountTests`, `test_extracting` | - |
| P5.8 | Every copy of a sentence is kept. A proof is used again only if text, scope and version fit | `IMPLEMENTED_AND_TESTED` | `app/pairing.py`, `evidence/assess.py` | `test_reference`, `test_decisions` | - |
| P5.9 | Rules first, people or a model for open prose. Quality of evidence is separate from truth | `IMPLEMENTED_AND_TESTED` | `evidence/assess.py`, `app/assisting.py` | `test_checks`, `test_assisting` | - |
| P5.10 | Support, contradiction, partial support, conflict, missing proof and out of scope. Decisions can be contested without being erased | `IMPLEMENTED_AND_TESTED` | `domain/records.py`, `app/reviewing.py` | `test_records.DomainRuleTests`, `test_grouping.TriageTests` | - |
| P5.11 | The project says who has authority for which question. The newest does not win by itself | `IMPLEMENTED_AND_TESTED` | `evidence/authority.py`, `project.py` | `test_decisions.DecisionTests` | - |
| P5.12 | Reverse coverage, examples as isolated tests, generated references with their origin | `IMPLEMENTED_AND_TESTED` | `app/surface.py`, `app/executing.py`, `app/referencing.py` | `test_inventory`, `test_executing`, `test_referencing` | - |
| P5.13 | Freeze captures, rules, revisions, links, decisions and scope. Tell imported, working, excepted and clean states apart | `IMPLEMENTED_AND_TESTED` | `observe/baseline.py`, `app/baselines.py` | `test_baseline`, `test_approving.LabelTests` | - |
| P5.14 | Direct changes first, each with its path. Only the first view is limited | `IMPLEMENTED_AND_TESTED` | `observe/impact.py`, `app/observing.py` | `test_observe.NoiseTests` | - |
| P5.15 | Places, causes and corrections are separate, and split or merge keeps their history | `IMPLEMENTED_AND_TESTED` | `review/causes.py`, `app/grouping.py` | `test_grouping.GroupTests` | - |
| P5.16 | Corrections are separate patches. Nobody closes their own work. A published page is checked again | `IMPLEMENTED_AND_TESTED` | `app/fixing.py`, `app/verifying.py` | `test_verifying.ClosingTests`, `test_verifying.SiteTests`, `test_fixing.ProposeTests` | Two names can belong to one person |
| P5.17 | One engine for console, machine output, skill, hook before a commit, MCP, CI and dashboard | `IMPLEMENTED_AND_TESTED` | `interfaces/commands.py`, `interfaces/agent.py`, `examples/change-checks` | `test_agent.ToolTests`, `test_checks_integration.RunningTests`, `test_dashboard.NumberTests` | - |
| P5.18 | Short and detailed reports and a full export, in English and Arabic with both directions | `IMPLEMENTED_AND_TESTED` | `report/compose.py`, `report/bidi.py`, `report/texts.py` | `test_pages`, `test_paper`, `test_parity` | - |
| P5.19 | HTML, Markdown, JSON, JSONL, CSV, XLSX, PDF and SARIF. Only approved data leaves | `IMPLEMENTED_AND_TESTED` | `app/reporting.py`, `report/share.py` | `test_parity.InventedTests`, `test_share` | - |
| P5.20 | CI advises first. Blocking, comments and crawling need a policy | `IMPLEMENTED_AND_TESTED` | `app/gating.py`, `app/changing.py` | `test_gating.ChangeGateTests`, `test_changing.CommentTests` | KazProof writes a comment as a file and posts nothing |
| P6 | The worked outcome with a plan, an old edition, a duty and a page that could not be read | `IMPLEMENTED_AND_TESTED` | `examples/one-release` | `test_release`, `test_unread` | - |
| P7.1 | Local and read-only by default. Going out needs a named destination, fields and a budget | `IMPLEMENTED_AND_TESTED` | `permissions.py`, `sources/fetch.py`, `assist/remote.py` | `test_permissions`, `test_layers`, `test_assistance.OfflineTests` | - |
| P7.2 | Record precision, recall, missing evidence, stale references, review time, false alarms and uncovered scope | `PARTIAL` | `tools/measure.py`, `tools/scale.py` | `test_measure`, `test_usage.LabelledSetTests`, `test_translated.LabelledTests` | Measured on made-up sets by one author. The time that people need was never measured |
| P7.3 | A changed line is a reason to look again and no proof. A skipped check proves nothing | `IMPLEMENTED_AND_TESTED` | `observe/affected.py`, `app/auditing.py` | `test_observe.OracleTests`, `test_unread` | - |
| P7.4 | Selectors and new sources are compared again. A cached answer needs the same dependencies and rules | `IMPLEMENTED_AND_TESTED` | `app/observing.py`, `app/following.py` | `test_replay`, `test_observe.RedefinedTests` | - |
| P7.5 | Independent of any archive, path, account, provider, language and host | `IMPLEMENTED_AND_TESTED` | `tools/release.py`, `pyproject.toml` | `test_packing`, `test_layers`, `test_assistance.OfflineTests` | - |
| P7.6 | No bulk rewriting, unattended publishing or service for many tenants | `IMPLEMENTED_AND_TESTED` | `app/fixing.py` | `test_fixing.PatchTests`, `test_agent.ToolTests` | Left out on purpose |

## Design

| ID | Requirement | Status | Code | Tests | What is limited or open |
| --- | --- | --- | --- | --- | --- |
| D1 | Python 3.11, SQLite, stored content, no network or other package needed. Layers point inward | `IMPLEMENTED_AND_TESTED` | `pyproject.toml`, `storage/database.py` | `test_layers`, `test_syntax`, `test_packing.ContentTests` | - |
| D2.1 | Versioned configuration, paths from the file, no ingestion of the own state, no escapes, state outside of a read-only checkout | `IMPLEMENTED_AND_TESTED` | `project.py`, `app/workspace.py` | `test_project`, `test_sources.FileCaptureTests` | - |
| D2.2 | Unknown keys, wrong dates and cycles are refused with their place before anything is read | `IMPLEMENTED_AND_TESTED` | `project.py` | `test_project` | - |
| D2.3 | A branch that nobody trusts grants no rights by its configuration | `IMPLEMENTED_AND_TESTED` | `app/changing.py`, `permissions.py` | `test_changing.TrustTests`, `test_permissions.PermissionTests` | - |
| D3.1 | Every record has a version, a project, an event and a stable ID. Revisions never change | `IMPLEMENTED_AND_TESTED` | `domain/records.py`, `storage/store.py` | `test_records`, `test_storage.StoreTests` | - |
| D3.2 | The entities of the table with their required data | `IMPLEMENTED_AND_TESTED` | `domain/records.py` | `test_records.DomainRuleTests` | Region and artifact are parts of the manifest and the locator, not records of their own |
| D3.3 | Imported IDs keep their origin. Moves keep an ID if the way is clear, else a person decides | `IMPLEMENTED_AND_TESTED` | `app/importing.py`, `extract/align.py`, `app/extracting.py` | `test_import.ReconciliationTests`, `test_resolve.AlignmentTests`, `test_extracting.RereadingTests` | - |
| D3.4 | Deterministic JSON, exact decimals, nulls for unknown fields, digests for all members, atomic exchange | `IMPLEMENTED_AND_TESTED` | `domain/wire.py`, `storage/folder.py`, `storage/blobs.py` | `test_records.WireTests`, `test_storage.BlobTests` | - |
| D4.1 | Import: safe paths, limits, versions and manifests before anything becomes active | `IMPLEMENTED_AND_TESTED` | `sources/archive.py`, `sources/audit.py` | `test_import.RejectionTests` | - |
| D4.2 | Import: IDs, duplicates, foreign keys, groups and totals are compared. Unknown fields are kept | `IMPLEMENTED_AND_TESTED` | `app/importing.py` | `test_import.ReconciliationTests` | - |
| D4.3 | Import: evidence is looked for again, and a sample never becomes full coverage | `IMPLEMENTED_AND_TESTED` | `app/importing.py`, `evidence/resolve.py` | `test_import`, `test_observe.ImportedTests` | - |
| D4.4 | Export and import again give the same records. A second import adds nothing | `IMPLEMENTED_AND_TESTED` | `sources/archive.py` | `test_import.ExportTests`, `test_scale.ImportTests` | - |
| D4.5 | Small batches, one writer, a cursor after durable output, a restart at the last step | `IMPLEMENTED_AND_TESTED` | `storage/store.py` | `test_storage.RunTests`, `test_operations.RunTests`, `test_earlier` | - |
| D4.6 | Backup and restoration together, migration and return, indexes from the records, an incomplete backup is told | `IMPLEMENTED_AND_TESTED` | `storage/recovery.py`, `storage/database.py` | `test_storage.RecoveryTests`, `test_storage.MigrationTests`, `test_operations.DamageTests` | A return after an upgrade needs the backup |
| D5.1 | First the question, then plan, version, region, language, audience, approval and time | `IMPLEMENTED_AND_TESTED` | `domain/scope.py`, `evidence/authority.py` | `test_records.ScopeTests`, `test_decisions` | - |
| D5.2 | Equal authorities that disagree are a conflict. Unknown scope is insufficient | `IMPLEMENTED_AND_TESTED` | `evidence/assess.py` | `test_decisions.DecisionTests` | - |
| D5.3 | Severity is impact, with reasons, and changes only by an event | `IMPLEMENTED_AND_TESTED` | `app/findings.py`, `app/reviewing.py` | `test_grouping.TriageTests`, `test_decisions.OwnerHistoryTests` | The first value comes from the statement or the kind of difference and is a proposal |
| D6.1 | Code: entry points, arguments, limits, precedence, defaults, aliases, and what stays unknown | `IMPLEMENTED_AND_TESTED` | `extract/interface.py`, `extract/flow.py` | `test_interface`, `test_usage` | Python only |
| D6.2 | Documents: regions, headings first, then search by words within scope. Similarity never decides | `IMPLEMENTED_AND_TESTED` | `compare/matching.py`, `compare/documents.py` | `test_compare_documents`, `test_comparing.ProposalTests` | Search by meaning is not built. It was optional |
| D6.3 | Published content: source, output and live version apart, with metadata, captions, links and texts for accessibility | `IMPLEMENTED_AND_TESTED` | `compare/published.py`, `evidence/rendered.py` | `test_site.PageTests`, `test_live.RenderingTests` | No script of a page is run |
| D6.4 | Languages: many to many, terms, exceptions, fallback, modality, polarity, gender, plural, numbers, mixed scripts | `IMPLEMENTED_AND_TESTED` | `compare/translated.py`, `compare/catalogs.py`, `extract/plurals.py` | `test_translated`, `test_catalogs` | English and Arabic vocabulary |
| D6.5 | Procedures: order, prerequisites, arguments, visible result and cleanup | `IMPLEMENTED_AND_TESTED` | `compare/documents.py`, `app/executing.py` | `test_compare_documents.ProcedureTests`, `test_executing.JudgingTests` | A missing step is seen when two documents are compared. A lone wrong procedure needs an example that is run |
| D6.6 | Scale: changed parts only, candidates instead of all pairs, missed matches measured, a reason for each | `PARTIAL` | `compare/matching.py`, `tools/scale.py` | `test_compare_documents.SearchTests`, `test_scale` | One changed sentence repeats the search for the whole collection. Captures and statements are incremental |
| D7.1 | Reverse edges from evidence, context, policy, inventories, languages and pages. Absence counts | `IMPLEMENTED_AND_TESTED` | `observe/graph.py`, `app/surface.py` | `test_graph`, `test_inventory` | - |
| D7.2 | Moves update the place, deletions end a proof, a broken selector is told, a lost base widens the check | `IMPLEMENTED_AND_TESTED` | `observe/changes.py`, `evidence/resolve.py` | `test_changes`, `test_resolve`, `test_observe.RecoveryTests` | - |
| D7.3 | Five groups at first, all of them in the export, and no limit hides a direct effect | `IMPLEMENTED_AND_TESTED` | `app/observing.py` | `test_observe.NoiseTests` | - |
| D7.4 | An incremental run equals a full one, and a difference is told | `IMPLEMENTED_AND_TESTED` | `app/observing.py`, `tools/replay.py` | `test_replay`, `test_observe.OracleTests` | - |
| D7.5 | A clean state needs complete coverage, no exception and an independent approval | `IMPLEMENTED_AND_TESTED` | `app/baselines.py` | `test_approving.LabelTests`, `test_approving.PeopleTests` | - |
| D8.1 | Causes need a shared mechanism. Merge, split, dispute, refusal and withdrawal have reasons | `IMPLEMENTED_AND_TESTED` | `review/causes.py`, `app/grouping.py` | `test_grouping.MechanismTests`, `test_grouping.DistinctTests` | - |
| D8.2 | A verifier who is not the editor, a new capture, a negative control and every place | `IMPLEMENTED_AND_TESTED` | `app/verifying.py` | `test_verifying.ControlTests`, `test_verifying.ClosingTests` | - |
| D8.3 | Commands share functions. Results on stdout, messages on stderr, one envelope | `IMPLEMENTED_AND_TESTED` | `interfaces/commands.py`, `app/outcome.py` | `test_cli`, `test_agent.ToolTests` | Some names differ from the proposal, see the [list](../docs/COMMANDS.md) |
| D8.4 | Codes 0, 1, 2, 3, 4 and 130. Missing evidence beats a success, and an error never passes | `IMPLEMENTED_AND_TESTED` | `interfaces/cli.py` | `test_cli`, `test_operations.ProcessTests`, `test_gating` | - |
| D9.1 | Text of sources and models is data. It grants nothing and starts nothing | `IMPLEMENTED_AND_TESTED` | `assist/checks.py`, `assist/prose.py`, `interfaces/agent.py` | `test_checks`, `test_assist.ProseTests`, `test_agent` | Attempts to instruct a model are marked by patterns. A model may still be misled, its answer stays a suggestion |
| D9.2 | Rights count before indexing, search, comparison, summary, export and cache. Titles and counts do not leak | `IMPLEMENTED_AND_TESTED` | `storage/withheld.py`, `app/viewing.py`, `report/share.py` | `test_withheld.LeakTests`, `test_viewing`, `test_share` | The state folder holds everything. Numbers of events can tell that something exists |
| D9.3 | Models get little, by a policy. Keys stay out of files and records. Usage is recorded. A failure stays open | `IMPLEMENTED_AND_TESTED` | `assist/redact.py`, `assist/budget.py`, `app/assisting.py` | `test_assist.RedactionTests`, `test_assist.KeyTests`, `test_assisting.PrivacyTests` | Private texts are found by patterns and named words |
| D9.4 | Examples run only in an isolated place that is tested first, or not at all | `IMPLEMENTED_AND_TESTED` | `execute/place.py`, `app/executing.py` | `test_isolation`, `test_executing.ProbeTests` | As strong as Docker, bwrap and the kernel |
| D9.5 | A later service separates readers, workers and administrators | `NOT_IMPLEMENTED` | - | - | There is no service. The design asks for this only before one exists (P05) |

## Quality

| ID | Requirement | Status | Code | Tests | What is limited or open |
| --- | --- | --- | --- | --- | --- |
| Q1.1 | Each change has its revision, commands, expected and seen results, failures and limits | `IMPLEMENTED_AND_TESTED` | `tools/work.py` | `test_work` | In [work/events](../work/README.md) and [evidence](../evidence/README.md) |
| Q1.2 | A reviewer who did not build it closes a stage | `BLOCKED` | - | - | Eleven acceptances are open |
| Q2.1 | Default 30 becomes 14, the pinned edition stays | `IMPLEMENTED_AND_TESTED` | `examples/retention` | `test_reference.ScenarioTests` | - |
| Q2.2 | An override for one plan, and no blanket change | `IMPLEMENTED_AND_TESTED` | `evidence/authority.py` | `test_reference.ScenarioTests` | - |
| Q2.3 | A duty of 30 days with changed behavior. A guide cannot close it | `IMPLEMENTED_AND_TESTED` | `app/surface.py` | `test_inventory.DutyTests`, `test_verifying.PromiseTests` | - |
| Q2.4 | A policy starts at midnight without a commit. A newer draft stays out | `IMPLEMENTED_AND_TESTED` | `app/observing.py` | `test_observe`, `test_decisions.DutyVersionTests` | - |
| Q2.5 | "Only when online" is lost. An equal sentence passes | `IMPLEMENTED_AND_TESTED` | `compare/documents.py` | `test_compare_documents.RelationTests` | - |
| Q2.6 | "Administrators only" becomes "all users" in Arabic. Another word order passes | `IMPLEMENTED_AND_TESTED` | `compare/translated.py` | `test_translated.LabelledTests`, `test_translated.RuleTests` | - |
| Q2.7 | An Arabic label, numeral or feminine pronoun changes. Another subject passes | `IMPLEMENTED_AND_TESTED` | `compare/translated.py`, `compare/catalogs.py` | `test_translated`, `test_catalogs.ComparisonTests` | - |
| Q2.8 | A template removes a warning or changes the text of a picture. A declared omission passes | `IMPLEMENTED_AND_TESTED` | `compare/published.py` | `test_site.PageTests`, `test_publishing.SiteAuditTests` | - |
| Q2.9 | The meaning of a parameter changes. A comment changes nothing | `IMPLEMENTED_AND_TESTED` | `compare/usage.py` | `test_linking.ChangeTests`, `test_usage` | - |
| Q2.10 | A count, price or benchmark loses its revision. A pinned one keeps its scope | `IMPLEMENTED_AND_TESTED` | `compare/figures.py` | `test_figures` | - |
| Q2.11 | One sentence on 30 pages: 30 places, one cause | `IMPLEMENTED_AND_TESTED` | `review/causes.py` | `test_grouping` | - |
| Q2.12 | A source that is closed or read in part. No false deletion | `IMPLEMENTED_AND_TESTED` | `sources/feed.py`, `app/capture.py` | `test_feed.PartialTests`, `test_unread` | - |
| Q2.13 | A symbol moves, vanishes or is split | `IMPLEMENTED_AND_TESTED` | `evidence/resolve.py` | `test_resolve.AnchorTests` | - |
| Q2.14 | A new setting that no page names. An internal one stays out by a rule | `IMPLEMENTED_AND_TESTED` | `app/surface.py` | `test_inventory.NewOptionTests` | - |
| Q2.15 | A provider invents a quotation or refuses | `IMPLEMENTED_AND_TESTED` | `assist/checks.py` | `test_checks.CitationTests`, `test_assisting` | - |
| Q3.1 | The import fixture with passes, withdrawals, samples and damaged rows. Return and second import | `IMPLEMENTED_AND_TESTED` | `app/importing.py` | `test_import` | - |
| Q3.2 | A private trial with the archive of the owner | `BLOCKED` | - | - | Decision P02. It follows the independent review |
| Q4.1 | Incremental against a complete reference for single and combined edits | `IMPLEMENTED_AND_TESTED` | `tools/replay.py` | `test_observe.OracleTests`, `test_replay` | - |
| Q4.2 | A noisy change with a thousand loose references | `IMPLEMENTED_AND_TESTED` | `observe/impact.py` | `test_observe.NoiseTests` | - |
| Q4.3 | Incomplete, stale, interrupted, damaged and wrongly restored states widen the check or stop | `IMPLEMENTED_AND_TESTED` | `app/observing.py`, `storage/recovery.py` | `test_observe.RecoveryTests`, `test_operations.DamageTests` | - |
| Q4.4 | An independent oracle for a part | `IMPLEMENTED_AWAITING_INDEPENDENT_REVIEW` | `tests/support/world.py` | `test_reference`, `test_observe.OracleTests` | It shares no resolver with the engine, but it has the same author |
| Q5.1 | 50 blinded cases with locked labels, slices, budgets and all scores | `IMPLEMENTED_AND_TESTED` | `assist/trial.py`, `examples/trial` | `test_trial` | The way only |
| Q5.2 | A measured pilot | `BLOCKED` | - | - | S09-06 and P03. No figure about a model is claimed |
| Q6.1 | One filtered view for each audience, short on one page, detailed with all evidence, full for machines | `IMPLEMENTED_AND_TESTED` | `app/projecting.py`, `report/share.py` | `test_report`, `test_share`, `test_paper.PageTests` | - |
| Q6.2 | Empty, thousands of findings, both languages, long links, markup, formulas, missing fonts | `IMPLEMENTED_AND_TESTED` | `report/xlsx.py`, `report/html.py`, `report/fonts.py` | `test_report.EmptyTests`, `test_sheets`, `test_paper.MissingTests`, `test_pages` | A PDF with 5,000 findings needs about 820 MB of memory |
| Q6.3 | The same totals in all formats | `IMPLEMENTED_AND_TESTED` | `app/reporting.py` | `test_parity` | - |
| Q6.4 | Layout, keyboard, print and work without a network | `IMPLEMENTED_AWAITING_INDEPENDENT_REVIEW` | `report/html.py` | `test_pages.HtmlTests`, `test_dashboard.PageTests` | Looked at in one browser. No screen reader was used |
| Q7.1 | 20 pages, 1,000 pages, 150,000 claims, 50,000 with 5,000 pages. Time, memory, storage, I/O, recall | `PARTIAL` | `tools/scale.py` | `test_scale` | [All sizes were measured](PERFORMANCE_REPORT.md). Runs with empty caches and the effort of people are missing, and the largest size ran once, with an earlier commit |
| Q7.2 | Cancellation, simultaneous starts, a lost lease, deletion, revocation, late events, broken output, a new folder | `IMPLEMENTED_AND_TESTED` | `storage/store.py`, `storage/recovery.py` | `test_operations`, `test_withheld`, `test_feed.OrderTests`, `test_storage.TogetherTests` | - |
| Q8.1 | All tasks have an outcome, and what is blocked is explained | `IMPLEMENTED_AND_TESTED` | `handoff/KNOWN_LIMITATIONS.md` | `test_matrix` | - |
| Q8.2 | New installation, sample, upgrade, return and removal on the declared systems | `IMPLEMENTED_AND_TESTED` | `tools/release.py` | `test_packing` | Windows and Linux. macOS was never tried |
| Q8.3 | Formats, commands, codes and limits fit the behavior. The tool checks its own guides | `IMPLEMENTED_AWAITING_INDEPENDENT_REVIEW` | `kazproof.toml`, `docs/COMMANDS.md` | `test_own_guides`, `test_walkthrough` | Key promises need an independent look |
| Q8.4 | The same package from a clean, pinned build. Dependencies, origin and contents are inspected | `IMPLEMENTED_AND_TESTED` | `tools/release.py` | `test_packing.ContentTests` | The same version of setuptools is needed |
| Q8.5 | Archives and reports are compared with the list of what may leave. Reviewer and result are recorded | `IMPLEMENTED_AWAITING_INDEPENDENT_REVIEW` | `tools/release.py` | `test_packing.ContentTests`, `test_share` | The check runs. A second reviewer has not signed it |
| Q8.6 | License, distribution, versions, contact, scope and return are decided by the owner | `BLOCKED` | - | - | S12-04 |
| Q8.7 | A separate approval for publishing | `BLOCKED` | - | - | P06. Nothing was published |
