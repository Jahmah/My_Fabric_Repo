# Microsoft Fabric Data Science and Analytics Domain

## Technical blueprint

**Status:** Recommended baseline architecture  
**Audience:** Engineering, data engineering, analytics engineering, data science, platform and security teams  
**Scope:** One Fabric domain serving both analytics and data science  
**Design principle:** Start simple, keep the boundaries explicit, and add workspaces or Lakehouses only when a measurable isolation, lifecycle, scale or ownership need appears.

## Executive decision

Use three environment-specific Fabric workspaces for the domain:

```text
Microsoft Fabric tenant / OneLake
└── Data Science and Analytics domain
    ├── dsa-dev-ws   ── dsa-dev-lh   (engineering and experimentation)
    ├── dsa-test-ws  ── dsa-test-lh  (integration and release validation)
    └── dsa-prod-ws  ── dsa-prod-lh  (operational analytics and approved ML)
```

Each workspace contains exactly one schema-enabled Lakehouse for this domain. The Lakehouse is the domain's storage and compute attachment point; the environment suffix keeps development, test and production data and item references separate.

Inside each Lakehouse, use schemas to represent logical layers and responsibilities:

```text
<environment Lakehouse>
├── bronze   raw or landed source-aligned data
├── silver   standardized, validated and conformed data
├── gold     curated analytics data products and reporting marts
├── ml       reusable features, labels, evaluation outputs and scores
├── ops      operational metadata, quality results and audit facts
└── dbo      Fabric-required default schema; do not use for new domain tables
```

This is the pragmatic starting point. It avoids an 18-Lakehouse design while preserving enough structure to support analytics, experimentation, security, deployment and future separation. A separate Lakehouse or workspace becomes justified when a workload needs a different security boundary, release cadence, capacity profile, owner, retention policy or regulatory treatment.

## Goals and non-goals

### Goals

- Give engineering one predictable place to build ingestion, transformation, analytics and ML workflows.
- Separate environments without duplicating the logical architecture.
- Keep raw data, curated data, ML features and operational evidence distinguishable.
- Make the design deployable through Git and Fabric deployment pipelines.
- Keep experiments reproducible without turning Lakehouse tables into an ungoverned artifact store.
- Support SQL, Spark, semantic models and notebooks over the same OneLake data.

### Non-goals for the initial release

- Creating a workspace for every team, subject area or medallion layer.
- Introducing a separate feature store, model-serving platform or real-time endpoint before a use case requires it.
- Treating Git as a backup or versioning mechanism for table and file data.
- Solving enterprise-wide data mesh governance in this domain blueprint.

## 1. Tenant and workspace topology

### 1.1 Tenant-level structure

Fabric provides the tenant and OneLake boundary. The domain should be represented as a coherent set of workspaces rather than as a collection of unrelated items. Workspaces are the primary control-plane boundary and are independently secured containers over OneLake.

Recommended tenant-level objects:

| Object | Recommendation | Notes |
|---|---|---|
| Fabric tenant | Existing organizational tenant | Use the organization's Microsoft Entra tenant and Fabric governance policies. |
| OneLake | OneLake for the tenant | Do not create a separate storage account for every layer unless a deliberate external-storage requirement exists. |
| Domain workspaces | Three: `dsa-dev-ws`, `dsa-test-ws`, `dsa-prod-ws` | Keep names stable; treat them as deployment targets. |
| Deployment pipeline | `dsa-release-pipeline` | Dev to Test to Prod. |
| Git repository | One source of truth for the solution | Connect the Dev workspace to the repository; do not create independent repositories per workspace. |
| Capacity | At least one paid Fabric capacity sized from measurements | Separate production capacity when contention or criticality warrants it. |
| Entra groups | Environment and role groups | Use groups instead of direct individual assignments wherever possible. |

### 1.2 Workspace responsibilities

| Workspace | Purpose | Data policy | Who writes here |
|---|---|---|---|
| `dsa-dev-ws` | Authoring, unit testing, exploration and ML experimentation | Non-production; may include masked or synthetic data unless approved for sensitive development access | Engineers, data scientists and automation identities |
| `dsa-test-ws` | Integration testing, reconciliation, performance checks and release candidate validation | Controlled test data; representative data is preferred, but use masking or sampling for sensitive data | Release automation and designated test engineers |
| `dsa-prod-ws` | Scheduled production ingestion, curated data products, semantic models and approved model scoring | Production data; operational access is restricted and audited | Release automation and production service identities |

The same logical item names should exist in each stage. Environment-specific endpoints, connections, schedules, secrets and capacity assignments must be configuration, not hard-coded notebook logic.

### 1.3 When to add another workspace

Add a workspace only when one or more of the following is true:

1. A dataset needs a stronger access boundary than the rest of the domain.
2. A team needs an independent release cadence and cannot coordinate through the shared domain pipeline.
3. The workload needs a different capacity or has a materially different performance profile.
4. A retention, residency, regulatory or ownership requirement cannot be satisfied by schemas, item permissions and OneLake security roles.
5. Production blast radius is too large to accept shared item administration.

Do not split merely because the Lakehouse has more tables. Use schemas and naming first.

## 2. Lakehouse and schema design

### 2.1 Lakehouse inventory

| Environment | Workspace | Lakehouse | Schema enabled | SQL analytics endpoint |
|---|---|---|---|---|
| Development | `dsa-dev-ws` | `dsa-dev-lh` | Yes | Auto-provisioned by Fabric |
| Test | `dsa-test-ws` | `dsa-test-lh` | Yes | Auto-provisioned by Fabric |
| Production | `dsa-prod-ws` | `dsa-prod-lh` | Yes | Auto-provisioned by Fabric |

Create the Lakehouses with schemas enabled. If creating them through the Fabric REST API, set `creationPayload.enableSchemas` to `true`. Every schema-enabled Lakehouse includes the `dbo` schema; leave it available for compatibility but do not use it for new domain objects.

### 2.2 Schema responsibilities

| Schema | Stores | Write pattern | Consumer contract |
|---|---|---|---|
| `bronze` | Source-aligned landings, raw extracts, immutable source snapshots, ingestion metadata | Pipelines, shortcuts and ingestion notebooks | Engineering-only except for controlled reconciliation |
| `silver` | Cleaned, standardized, deduplicated and conformed entities | Transformation notebooks or Dataflows Gen2 | Reusable engineering and ML input |
| `gold` | Curated facts, dimensions, aggregates and analytics data products | Curated transformation jobs | Semantic models, SQL consumers and approved analysts |
| `ml` | Feature tables, labels, train/test manifests, evaluation summaries, batch scores and model monitoring facts | ML jobs and scoring pipelines | Data science and operational consumers |
| `ops` | Pipeline runs, row counts, data quality results, freshness, reconciliation and audit facts | Orchestration and quality jobs | Engineers, platform operations and governance |
| `dbo` | Default Fabric schema | Avoid for new objects | Compatibility only |

In the development Lakehouse only, a `scratch` schema may be added for short-lived exploratory tables. It must have an owner, a retention rule and a cleanup job. It is not a promoted contract and must not be referenced by Test or Production items.

### 2.3 Table and folder conventions

Use lowercase snake case for schemas and tables. Avoid spaces, punctuation and environment suffixes inside table names because the Lakehouse name already conveys the environment.

```text
<schema>.<subject>_<entity>
bronze.crm_customer
silver.customer
gold.customer_360
gold.order_daily
ml.customer_churn_features
ml.customer_churn_scores
ops.pipeline_run
ops.data_quality_result
```

Recommended table rules:

- Source-aligned Bronze tables retain source semantics and include ingestion metadata such as `ingested_at_utc`, `source_system`, `source_extract_id` and `record_hash`.
- Silver tables use stable business or surrogate keys, explicit data types, UTC timestamps and documented nullability.
- Gold tables are consumer contracts. Do not expose an intermediate transformation table as a Gold product merely to make a report work.
- ML feature tables include `entity_id`, `as_of_date` or `feature_timestamp`, feature values, label fields when applicable, and a feature-set version.
- Operations tables include run identifiers and links to the pipeline, notebook, source and target objects.
- Partition only when a measured workload benefits from it. Prefer a useful date or event-time partition over high-cardinality keys.
- Use Delta tables for Silver, Gold, ML and Ops. Keep raw source formats in Bronze when preserving the source is valuable; convert to Delta when engineering needs transactional or queryable behavior.

### 2.4 Data flow across schemas

```text
Sources
  │
  ├── Copy, shortcut or ingestion notebook
  ▼
bronze ── quality gate and standardization ──► silver
                                              │
                                              ├── business rules and aggregates ──► gold
                                              │                                      │
                                              │                                      └── semantic models and reports
                                              │
                                              └── feature engineering ──► ml ──► train / score / monitor

All stages write run status, row counts, freshness and quality results to ops.
```

### 2.5 Consumer access

- Engineers use Spark notebooks and the Lakehouse explorer for transformation and troubleshooting.
- SQL consumers use the Lakehouse SQL analytics endpoint, which is read-only over the Delta tables.
- Analysts and business users consume Gold through a Power BI semantic model, preferably Direct Lake where the data shape and security model support it.
- External consumers should use a controlled semantic model, SQL endpoint or a governed shortcut rather than browsing Bronze.

## 3. Fabric item inventory by environment

The inventory below is the target baseline. Item names are examples and should remain stable across stages.

### 3.1 Core items in all three workspaces

| Item type | Example name | Dev | Test | Prod | Responsibility |
|---|---|---:|---:|---:|---|
| Lakehouse | `dsa-<env>-lh` | Yes | Yes | Yes | Domain storage and Delta tables |
| Ingestion pipelines | `pl_ingest_<source>` | Yes | Yes | Yes | Schedule and coordinate source landing |
| Transformation pipelines | `pl_transform_domain` | Yes | Yes | Yes | Orchestrate Bronze to Silver to Gold |
| Quality pipeline | `pl_quality_gate` | Yes | Yes | Yes | Run checks and block promotion or publication on failure |
| ML pipeline | `pl_ml_train_score` | Yes | Yes | Yes | Coordinate feature creation, training or batch scoring |
| Bronze notebooks | `nb_bronze_<source>` | Yes | Yes | Yes | Source-specific ingestion or repair logic |
| Transformation notebooks | `nb_silver_standardize`, `nb_gold_publish` | Yes | Yes | Yes | Reusable transformation code |
| Feature notebook | `nb_ml_build_features` | Yes | Yes | Yes | Generate versioned feature tables |
| Scoring notebook | `nb_ml_batch_score` | Yes | Yes | Yes | Score approved model versions |
| Quality notebook | `nb_quality_checks` | Yes | Yes | Yes | Reusable assertions and profiling |
| Maintenance notebook | `nb_maintenance_delta` | Yes | Yes | Yes | Optimize, vacuum and maintain tables where required |
| Fabric Environment | `env_dsa_runtime` | Yes | Yes | Yes | Spark runtime, Python libraries and compute settings |
| Semantic model | `sm_dsa_gold` | Yes | Yes | Yes | Certified analytics model over Gold |
| Semantic model | `sm_dsa_operations` | Yes | Yes | Yes | Pipeline freshness and quality monitoring |
| Report | `rpt_dsa_overview` | Yes | Yes | Yes | Consumer-facing analytics, if required |

### 3.2 Development-only items

| Item | Purpose | Guardrail |
|---|---|---|
| `scratch` schema | Temporary analysis tables | TTL and cleanup; never a production dependency |
| `exp_<usecase>` ML experiments | MLflow experiments and run comparison | Name by business use case, not by person or date |
| Feature branches or feature workspaces | Isolate material changes | Merge through review; delete when complete |
| Prototype notebooks | Explore APIs or algorithms | Promote only after refactoring into a supported notebook or package |

### 3.3 Test-stage additions

Test may contain release-validation notebooks such as `nb_release_smoke` and `nb_reconciliation`. They should be short-running, deterministic and safe to execute repeatedly. Test is also the stage for validating deployment rules, Lakehouse bindings, data contracts, semantic model refreshes and ML model packaging.

### 3.4 Production additions

Production may contain an approved `mdl_<usecase>` Fabric ML model item for each operational model, plus `nb_ml_monitor` or a monitoring pipeline for drift, performance and data freshness. Production should not contain interactive scratch notebooks, unapproved experiments or manually maintained copies of data.

## 4. Naming conventions

Use a stable, searchable convention. The examples below use `dsa` as the domain code.

| Object | Pattern | Example |
|---|---|---|
| Workspace | `dsa-<env>-ws` | `dsa-dev-ws` |
| Lakehouse | `dsa-<env>-lh` | `dsa-prod-lh` |
| Pipeline | `pl_<purpose>_<scope>` | `pl_ingest_crm`, `pl_transform_domain` |
| Notebook | `nb_<layer-or-purpose>_<scope>` | `nb_silver_customer`, `nb_ml_build_features` |
| Environment | `env_<domain>_<env>` | `env_dsa_prod` |
| Semantic model | `sm_<domain>_<product>` | `sm_dsa_gold` |
| Report | `rpt_<domain>_<product>` | `rpt_dsa_overview` |
| Experiment | `exp_<usecase>` | `exp_customer_churn` |
| ML model | `mdl_<usecase>` | `mdl_customer_churn` |
| Schema | `<layer-or-purpose>` | `bronze`, `silver`, `gold`, `ml`, `ops` |
| Table | `<subject>_<entity>` | `order_daily`, `customer_churn_features` |
| Entra group | `sg-fabric-dsa-<env>-<role>` | `sg-fabric-dsa-prod-viewer` |

Use hyphens for Fabric item names and underscores for SQL identifiers. Do not encode team member names, dates or ticket numbers in persistent item names.

## 5. Analytics workflow

1. **Ingest:** A pipeline lands data through a source connector, a copy activity, a shortcut or a notebook. It records the source extract ID and ingestion timestamp.
2. **Validate Bronze:** Lightweight checks confirm that the expected files, tables, columns and row volumes arrived. Failures are written to `ops.data_quality_result` and stop dependent processing.
3. **Standardize Silver:** Notebooks or Dataflows Gen2 normalize types, time zones, codes, keys and duplicates. The output is Delta in `silver`.
4. **Publish Gold:** Curated transformations create facts, dimensions, aggregates and domain data products in `gold`. Each product has an owner, grain, key definition, refresh expectation and quality rules.
5. **Refresh semantic models:** A controlled refresh or Direct Lake metadata update exposes Gold to report consumers. The semantic model is the presentation and business-measure contract.
6. **Monitor:** Pipeline status, freshness, row counts, reconciliation, quality failures and semantic model refresh outcomes are written to `ops` and surfaced in `sm_dsa_operations`.

Prefer idempotent transformations. A rerun for the same source extract should either produce the same result or clearly replace the same partition/version. Avoid notebooks that depend on the state of an interactive session.

## 6. Data science and ML workflow

### 6.1 Experiment-storage decision

Use Fabric ML experiments and MLflow as the primary system of record for experiment runs. Store parameters, metrics, tags, code version, environment details and model artifacts through the Fabric-supported MLflow integration. Register the selected model as a Fabric ML model item.

Use the `ml` schema for reusable, governed data rather than for every temporary experiment artifact:

| ML object | Location |
|---|---|
| Reusable training features | `ml.<usecase>_features` |
| Training/validation/test manifests | `ml.<usecase>_dataset_manifest` |
| Evaluation summaries | `ml.<usecase>_evaluation` |
| Batch predictions | `ml.<usecase>_scores` |
| Model monitoring facts | `ml.<usecase>_monitoring` |
| Run metadata needed by operations | `ops.ml_run` |
| Experiment runs and MLflow metadata | Fabric ML experiment item, for example `exp_customer_churn` |
| Registered model versions | Fabric ML model item, for example `mdl_customer_churn` |
| Large, non-query artifacts | A controlled `Files/ml_artifacts/<usecase>/<run_id>/` path only when needed, with a link from the run metadata |

This balances discoverability and reproducibility with storage discipline. Do not use an open-ended `ml` table or Files folder as a substitute for experiment tracking.

### 6.2 End-to-end ML workflow

1. Build point-in-time-correct features from Silver or Gold into `ml`.
2. Create a train/validation/test manifest with the feature-set version, time window, code commit and data snapshot.
3. Train in a notebook or Spark job attached to the domain Lakehouse and environment.
4. Log runs to the named Fabric ML experiment using MLflow. Capture parameters, metrics, tags, artifacts, data references and code commit.
5. Compare runs using the experiment UI or MLflow APIs. Record the acceptance metric and evaluation evidence.
6. Register the selected model as a versioned Fabric ML model item. Require review before production use.
7. Deploy the same model definition to Test, run a deterministic smoke test and compare expected metrics.
8. Promote the approved model to Production and run scheduled batch scoring into `ml.<usecase>_scores`.
9. Publish scores to Gold or a semantic model only after score freshness, row counts and model-version checks pass.
10. Monitor drift, missing features, score distributions, performance labels when available, and pipeline failures. Retire model versions with an explicit decision record.

Real-time model endpoints are an optional later capability. Start with batch scoring unless the product requirement has a measured latency target that batch cannot satisfy.

## 7. Security and governance

### 7.1 Workspace access

Assign Microsoft Entra groups to workspace roles:

| Role | Typical membership | Use |
|---|---|---|
| Admin | Fabric/platform owners | Workspace settings, security and lifecycle administration; keep small |
| Member | Domain technical owners | Manage items, security roles and release-related configuration |
| Contributor | Engineers, data scientists and automation identities | Create and modify items and write data in Dev or controlled Test |
| Viewer | Analysts, business consumers and read-only operators | View approved items and consume governed data |

Use separate groups per environment. A person who can contribute in Dev should not automatically contribute in Production.

### 7.2 Data-plane controls

- Use OneLake security roles for granular table, folder, schema, row and column access where workspace Viewer access is not sufficient.
- Use SQL endpoint permissions and semantic model RLS/OLS/CLS for consumer-facing access, with the identity flow tested end to end.
- Keep sensitive columns out of Gold unless the consumer need is explicit. Mask, tokenize or exclude them in Silver-to-Gold transformations.
- Apply sensitivity labels and catalog metadata according to organizational policy.
- Use service principals or managed identities for automation where supported. Store credentials and secrets in approved connection objects or a secret manager; never embed them in notebooks, pipelines or Git.
- Record security-role changes, deployment approvals and production model approvals as auditable events.

The one-Lakehouse design has a shared control-plane boundary. If two datasets require mutually exclusive administrators or cannot share an operational blast radius, split them into separate workspaces and Lakehouses.

## 8. Capacity and performance

Do not select capacity from storage volume alone. Size it from concurrent interactive queries, Spark jobs, pipeline activity, semantic model refreshes and ML training workloads.

### 8.1 Recommended starting posture

1. Run a representative benchmark using the intended sources, row volumes, Spark jobs, semantic model and ML training shape.
2. Use the Fabric capacity metrics app to measure CU consumption, throttling, concurrency, long-running operations and peak windows.
3. Start with the smallest paid F SKU that meets the measured baseline with headroom; do not treat a specific SKU as a permanent architecture decision.
4. Keep Dev and Test on a shared non-production capacity when cost control is important and their workloads are interruptible.
5. Move Production to its own capacity when production freshness, user experience or ML schedules are affected by non-production activity.

### 8.2 Performance guardrails

- Prefer Delta for Silver, Gold, ML and Ops.
- Keep transformations incremental and avoid full-table rewrites when a watermark or partition strategy is safe.
- Compact small files and maintain tables on a schedule appropriate to write volume.
- Use V-Order or similar write optimizations only after measuring the CPU-versus-read tradeoff.
- Avoid high-cardinality partitions and unbounded notebook output.
- Separate interactive exploration from scheduled production jobs through workspace and capacity policy.
- Define service-level objectives for freshness, pipeline completion, semantic model availability and ML scoring completion.

Capacity throttling is a capacity-level condition. A problem in one workspace can affect other workloads sharing that capacity, so monitor by workload and stage rather than by workspace name alone.

## 9. Git, CI/CD and deployment approach

### 9.1 Source-control model

Use one repository as the source of truth for the complete domain solution. The repository can be organized by environment-independent item definitions and supporting code:

```text
fabric-dsa/
├── fabric-items/
│   ├── lakehouse/
│   ├── notebooks/
│   ├── pipelines/
│   ├── environments/
│   ├── semantic-models/
│   └── reports/
├── src/
│   ├── ingestion/
│   ├── transformations/
│   ├── quality/
│   └── ml/
├── tests/
├── config/
│   ├── dev/
│   ├── test/
│   └── prod/
└── README.md
```

Connect `dsa-dev-ws` to the repository. Use feature branches and pull requests for changes that affect production items. Use a single Git source of truth instead of connecting each workspace to a separate repository.

### 9.2 Promotion path

```text
Feature branch
   │ pull request, lint, unit tests, security checks
   ▼
dsa-dev-ws
   │ integration tests, data-contract checks, deployment plan
   ▼
dsa-test-ws
   │ approval, smoke tests, reconciliation, semantic refresh test
   ▼
dsa-prod-ws
   │ post-deployment refresh, monitoring and rollback decision
```

Use Fabric deployment pipelines for Dev-to-Test-to-Prod promotion. Use deployment rules or autobinding for environment-specific connections, Lakehouse bindings, parameters and schedules. Keep production approvals outside the notebook code path.

### 9.3 What Git and deployment do not do

Fabric Git integration and deployment pipelines track item metadata and definitions; they do not version or overwrite the data in Lakehouse tables and Files. A newly deployed target Lakehouse may be empty and still require a controlled bootstrap or backfill. Plan data seeding, reference data promotion, schema migration and rollback separately from item deployment.

### 9.4 Release checks

Every release should check:

- Item definitions are valid and dependencies are deployed in the right order.
- Notebook and pipeline references resolve to the stage-specific Lakehouse.
- Environment variables, connections and schedules point to the right stage.
- Data contracts and schema compatibility tests pass.
- Quality gates pass on representative Test data.
- Semantic models refresh and core measures return expected results.
- ML models load, score a known test set and emit the expected model version.
- Production deployment is traceable to a Git commit, release identifier and approver.

## 10. Technical caveats and decisions to revisit

1. **Schema-enabled Lakehouse limitations:** A schema-enabled Lakehouse is the right starting point, but direct workspace-level sharing and direct external ADLS table metadata have limitations. Use OneLake shortcuts or a controlled consumer workspace when required.
2. **Schema changes are contract changes:** Moving or renaming a table requires updating notebooks, pipelines, SQL queries and semantic models. Treat schema and table renames like versioned API changes.
3. **SQL analytics endpoint is read-only:** Use Spark or a write-capable pipeline to change Lakehouse data; use the SQL endpoint for query and governed SQL access.
4. **Delta discovery matters:** The SQL endpoint is designed around Delta tables. Preserve raw source formats in Bronze only when needed; convert data that must be queried through the endpoint.
5. **Git is not a data backup:** Data recovery, retention, soft-delete behavior, exports and backfills need their own operational design.
6. **MLflow capabilities evolve:** Confirm the tenant's supported MLflow tracking experience and any preview feature status before making it a hard dependency for a production control.
7. **Identity mode affects security:** Test the exact combination of workspace roles, OneLake roles, SQL permissions, semantic model identity and Direct Lake or SQL access mode with real Entra groups.
8. **Shared Lakehouse means shared blast radius:** A bad write, maintenance job or overly broad role can affect multiple layers. Use role separation, quality gates and, when necessary, split the workload.
9. **Capacity is not infinite concurrency:** Spark training, semantic refresh and interactive SQL can contend. Measure and separate capacities when the service-level objectives require it.
10. **Model deployment is more than item movement:** A promoted model needs compatible feature tables, environment libraries, scoring code, schedules, monitoring and a rollback path.

## 11. Implementation TODO plan

### Phase 0: Confirm decisions and guardrails

- [ ] Confirm the domain code, owner groups and naming prefix.
- [ ] Confirm the three workspace names and environment ownership.
- [ ] Confirm which data is permitted in Dev and whether masking is mandatory.
- [ ] Identify initial analytics products and one ML use case for the pilot.
- [ ] Set the minimum data-quality, freshness and release gates.
- [ ] Choose the initial Git provider and repository.
- [ ] Define the production approval path and incident owner.

**Exit:** Signed architecture decision record and named owners for platform, data, analytics and ML.

### Phase 1: Fabric foundation

- [ ] Create or validate the Fabric capacity and monitoring access.
- [ ] Create `dsa-dev-ws`, `dsa-test-ws` and `dsa-prod-ws`.
- [ ] Create one schema-enabled Lakehouse per workspace.
- [ ] Create `bronze`, `silver`, `gold`, `ml` and `ops` schemas; retain `dbo` unused.
- [ ] Create Entra groups for Admin, Member, Contributor, Viewer and automation per environment.
- [ ] Configure sensitivity labels, tenant policies and OneLake security prerequisites.
- [ ] Create the `dsa-release-pipeline` deployment pipeline.

**Exit:** Engineers can sign in with group-based access, see the correct workspace, and no user has accidental production write access.

### Phase 2: Git and item scaffolding

- [ ] Create the single repository and connect Dev to the main development branch.
- [ ] Create the Fabric Environment item and pin the supported Spark runtime and libraries.
- [ ] Create empty notebooks, pipelines, semantic models and reports using the naming standard.
- [ ] Define environment configuration and connection bindings outside notebook code.
- [ ] Add linting, unit-test and dependency validation to pull requests.
- [ ] Deploy the item scaffold to Test and Production.

**Exit:** A no-data release can move from Dev to Test to Prod with predictable bindings and an auditable commit.

### Phase 3: Analytics vertical slice

- [ ] Choose one source and land it in `bronze`.
- [ ] Implement Bronze checks and operational logging.
- [ ] Transform the source into a conformed `silver` entity.
- [ ] Publish one Gold fact or dimension with a documented grain and owner.
- [ ] Create `sm_dsa_gold` and a small validation report.
- [ ] Add freshness, row-count, duplicate and reconciliation checks.
- [ ] Validate SQL endpoint, semantic model and RLS behavior with test groups.

**Exit:** One end-to-end analytics product is refreshed on schedule with visible quality and operations evidence.

### Phase 4: ML vertical slice

- [ ] Create one named Fabric ML experiment and one ML model item.
- [ ] Build point-in-time-correct features in `ml`.
- [ ] Capture dataset manifest, feature version, code commit and environment in each run.
- [ ] Train and compare models with MLflow tracking.
- [ ] Register one candidate model and run Test scoring against a known dataset.
- [ ] Write batch scores and model-version metadata to `ml` and `ops`.
- [ ] Add a minimal monitoring view for freshness, missing features and score distribution.

**Exit:** A model can be reproduced, reviewed, promoted and batch-scored without manual file copying.

### Phase 5: Production hardening

- [ ] Add rollback or previous-model selection to the scoring workflow.
- [ ] Add alerting for failed pipelines, stale data, quality failures and capacity throttling.
- [ ] Validate backup, retention, recovery and backfill procedures.
- [ ] Complete a least-privilege review of workspace, item, OneLake, SQL and semantic-model access.
- [ ] Record capacity benchmark results and define thresholds for a production capacity split.
- [ ] Document operational runbooks and on-call ownership.

**Exit:** The domain meets its agreed service-level objectives and can recover from a failed deployment or data load.

### Phase 6: Scale-out triggers

Revisit the one-Lakehouse design when one of these conditions is observed and documented:

- A team or dataset needs independent administration or a hard security boundary.
- Dev/Test/Prod deployment is no longer a sufficient lifecycle boundary.
- A workload requires independent capacity scaling or a separate compute profile.
- Tables or files exceed practical discoverability and ownership can no longer be clear through schemas and catalog metadata.
- ML workloads need a dedicated serving or feature-management platform.
- Data residency, retention or regulatory constraints require separate storage boundaries.

## 12. Reference documentation

The design uses current Microsoft Fabric capabilities and should be rechecked against tenant-specific feature availability before implementation:

- [Implement medallion lakehouse architecture in Fabric](https://learn.microsoft.com/en-us/fabric/onelake/onelake-medallion-lakehouse-architecture)
- [Lakehouse schemas](https://learn.microsoft.com/en-us/fabric/data-engineering/lakehouse-schemas)
- [What is the SQL analytics endpoint for a Lakehouse?](https://learn.microsoft.com/en-us/fabric/data-engineering/lakehouse-sql-analytics-endpoint)
- [Lakehouse Git integration and deployment pipelines](https://learn.microsoft.com/en-us/fabric/data-engineering/lakehouse-git-deployment-pipelines)
- [Plan CI/CD for Microsoft Fabric solutions](https://learn.microsoft.com/en-us/fabric/fundamentals/understand-best-practices-fabric-cicd)
- [Analyze and train data in Microsoft Fabric](https://learn.microsoft.com/fabric/fundamentals/analyze-train-data)
- [Machine learning experiments in Fabric](https://learn.microsoft.com/en-gb/fabric/data-science/machine-learning-experiment)
- [OneLake security roles, permissions and scopes](https://learn.microsoft.com/fabric/onelake/security/data-access-control-model)
- [Roles in workspaces in Microsoft Fabric](https://learn.microsoft.com/en-us/fabric/fundamentals/roles-workspaces)
- [Plan your capacity size](https://learn.microsoft.com/fabric/enterprise/plan-capacity)
- [Understand capacity throttling and smoothing](https://learn.microsoft.com/fabric/enterprise/throttling)

## Final recommendation

Adopt the three-workspace, one-schema-enabled-Lakehouse-per-workspace baseline for the first implementation. Treat schemas, item contracts, group-based access, MLflow tracking and deployment automation as the control points that keep the design disciplined. Delay additional Lakehouses and workspaces until a real isolation, capacity, lifecycle or governance requirement makes the split valuable.
