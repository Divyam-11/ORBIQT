# OrbiQT Sat-XAI UML diagrams

This directory is the source-controlled UML set for the project. The diagrams
are based on the current FastAPI backend, Next.js frontend, pairwise ranker,
canonical physics, CPSS scheduler, SQLite persistence, and external data
providers.

The source format is PlantUML. Each file can be rendered with any PlantUML
desktop, server, or command-line renderer. The Mermaid companion sources are
the diagrams that can also be opened as editable FigJam diagrams.

Rendered SVGs are checked in under `rendered/`, using the same numeric file
names as their PlantUML sources.

PDF exports are available under `output/pdf/uml/`, with one single-page PDF per
diagram.

## Diagram inventory

| File | UML view | Scope |
| --- | --- | --- |
| 01-use-case.puml | Use case | Browser operator, ML engineer, data providers, and system capabilities |
| 02-component-architecture.puml | Component | Next.js, FastAPI routers, runtime services, persistence, artifacts, and providers |
| 03-backend-class-model.puml | Class | Core Python service and CPSS domain classes |
| 04-pass-simulation-sequence.puml | Sequence | POST /simulate-pass from browser request to ranked response |
| 05-live-orbit-stream-sequence.puml | Sequence | Live orbit SSE, reconnect, heartbeat, and polling fallback |
| 06-cpss-stream-sequence.puml | Sequence | CPSS warm-up, fleet stepping, frames, and final report |
| 07-ml-training-activity.puml | Activity | Dataset generation, chronological split, ranker training, and evaluation |
| 08-pass-lifecycle-state.puml | State | Pass simulation lifecycle and degraded paths |
| 09-cpss-runtime-state.puml | State | Lazy policy runtime and stream lifecycle |
| 10-deployment.puml | Deployment | Browser, frontend host, backend host, artifacts, database, and providers |
| 11-persistence-erd.puml | ER/data model | SQLite tables, keys, and logical relationships |
| 12-package-dependencies.puml | Package | Backend, frontend, data pipeline, model artifacts, and test boundaries |

## Rendered diagrams

Every PlantUML source above has a corresponding SVG in `rendered/`, including
the use-case, component, class, sequence, activity, state, deployment, ER, and
package views.

## Mermaid sources for editable diagrams

| File | Visual view |
| --- | --- |
| 02-component-architecture.mmd | Architecture flowchart |
| 04-pass-simulation-sequence.mmd | Pass simulation sequence |
| 05-live-orbit-stream-sequence.mmd | Live orbit SSE sequence |
| 06-cpss-stream-sequence.mmd | CPSS stream sequence |
| 07-ml-training-activity.mmd | ML training activity flow |
| 08-pass-lifecycle-state.mmd | Pass lifecycle state machine |
| 09-cpss-runtime-state.mmd | CPSS runtime state machine |
| 11-persistence-erd.mmd | Persistence ER diagram |

## Reading notes

- The pairwise ranker orders samples inside a pass. It does not replace the
  deterministic link-budget physics or capacity calculation.
- The live legacy pass path currently records nominal weather fallback
  provenance. The shared WeatherService is represented as an available service
  and as a known integration boundary.
- The CPSS runtime is loaded lazily on first status, warmup, rollout, or stream
  use. A failed policy load should not prevent the FastAPI application from
  starting.
- The persistence relationships show logical ownership where the current
  SQLite schema does not declare every foreign key, especially inference
  events.
