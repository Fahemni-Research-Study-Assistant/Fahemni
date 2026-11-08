NotebookLM implementation investigation — 5 November 2026

This report describes the shipped application at https://notebook.google.com/, using local REA captures and static inspection of script text retained by REA. “Confirmed” means directly present in a capture or shipped implementation; each finding distinguishes those two forms of evidence. “Inferred” connects observations without a runtime call trace. “Unknown” means the investigation did not establish the claim. Minified symbol names describe this build, not original TypeScript names.

**Evidence and scope**

| Reference | Local artifact / Evidence ID | What it establishes |
|---|---|---|
| H | [Historical dashboard](/home/wesalsoliman/tools/rea-lab/notebook-page.json), `ev_27a33d211ea33af22038d32428e35033991a148dc6fc4d9d639607dbb0ec2220` | Dashboard DOM/accessibility at 19:35 UTC |
| B1/B2 | Existing notebook-bundle.json / notebook-bundle-v2.json, `ev_499e79c64b5b2e12b15f1e6f927befac67b385a77845ec1b1601354b1566f791` / `ev_38f8b537a84655ce9077b59fc420106aafcf0feb3b5a4c4a1882190b4f15eaee` | Four small same-origin scripts, incomplete application coverage |
| T | [targets.json](targets.json), `ev_90389731a88115f5a37fc2f5ac6eea1e17d5387a20373a49a327964673e63124` | Current browser target discovery |
| P | [page-current.json](page-current.json), `ev_29bccde56eb41c00e299beeb70acbac92146d89f2d1a92ad97ec866775c564be` | Dashboard DOM, loaded script inventory and retained script text, 20:14:43–20:14:59 UTC |
| N | [reload-network.json](reload-network.json), `ev_19a915779f257a189439d94bf672744cf5f75fa969dacda1f941901438398970` | Website-generated requests during a dashboard reload |
| P2 | [page-after-reload.json](page-after-reload.json), `ev_3e4879367d3cd3417eeaedd0450be237156d675c7526855d2d68f05fcd2a4121` | Dashboard still rendered after a failed notebook-link click |

**Confirmed — capture correction.** The current target is `F4E81F4CB8DF826FE3D02AA8FBCD1F73`; the old target was `5C1A7219AD70094E9FD261D7826D15BF`. Both old bundle analyses examined the same four small scripts. H excluded 35 scripts because their origins were outside the selected scope. B1/B2 explicitly say application route coverage is unknown. Their empty route/endpoint inventories do not mean the application lacks routes or APIs. P added the Google static-script origins and retained the actual application bundles. [T; H.completeness; B1/B2.route_inventory; P.scripts]

**Confirmed — script identity.** Extracted files below are byte-for-byte verified against the SHA-256 recorded in P. They were read as text, not executed. The [manifest](scripts-manifest.json) preserves original URLs and script keys.

| Extracted file | Observed module | UTF-8 bytes | SHA-256 |
|---|---|---:|---|
| [script-10.js](script-10.js) | LabsTailwindUi `_b` | 4,579,777 | `ee1e8d211c1811632d58928cd2eebc17922f3bab1ed9d2622cdd3a088390af41` |
| [script-19.js](script-19.js) | `Ai5g0d` dashboard | 672,241 | `458807d4631519b2466286a4e9ae00da555a57e57fb9bd0a5b116520bc1b9984` |
| [script-0.js](script-0.js) | `Co2S3b` | 9,920 | `49ff9fac68af75f318fd31d5c6809c476910e0041a57ab695ee879da87c58eab` |
| [script-7.js](script-7.js) | `l6Dq3b` registration stub | 222 | `b68ea9cfee44a9a68600c2b15dd3184d6c259ea09381fa8f1829fa30800e24bf` |
| [script-21.js](script-21.js) | `jpLKs` registration stub | 221 | `c886d05639978e4a0d2aedc58a859efee7a4569a5f8ad4a7a7f293e15fdc0882` |

**1. The dashboard component hierarchy and responsibilities**

**Confirmed — rendered structure.** The historical DOM has this containment tree; ordinary layout wrappers are abbreviated. Node numbers refer to H.dom.nodes. P confirms the same major components with different snapshot indices.

```text
LABS-TAILWIND-ROOT #150
└─ layout DIV #151
   ├─ ROUTER-OUTLET #152
   └─ WELCOME-PAGE #153
      ├─ PAGE-HEADER #154
      │  ├─ LABS-TAILWIND-LOGO
      │  ├─ NB-BUTTON
      │  ├─ MINI-SEARCH-PILL → NB-ICON-BUTTON
      │  ├─ GET-APP-BUTTON
      │  └─ TITLE-BAR-SETTINGS → EXTENDABLE-BUTTON → NB-ICON-BUTTON
      └─ dashboard layout / sort / create controls
         └─ PROJECT-TABLE #329
            └─ TABLE[mat-table]
               ├─ header row
               └─ repeated notebook rows
                  ├─ title anchor
                  ├─ metadata cells (layout-dependent)
                  └─ PROJECT-ACTION-BUTTON
                     ├─ NB-ICON-BUTTON → BUTTON → MAT-ICON
                     └─ MAT-MENU
```

**Confirmed — outlet relationship.** ROUTER-OUTLET and WELCOME-PAGE are siblings in the rendered DOM. The outlet is the insertion anchor, not a DOM wrapper containing the routed component. The root compiled template contains router-outlet, and its bootstrap registers the recovered route table. [H nodes 151–153; script-10.js lines 6442, 7603, 7747]

**Confirmed — code ownership.** `_.KA` is WELCOME-PAGE and `D8` is PROJECT-TABLE, established by their compiled component selector declarations. WELCOME-PAGE owns collection selection, view mode, search, sorting, sections, loading and navigation. It passes selected arrays into PROJECT-TABLE, which is a presentation component. A sibling PROJECT-GRID implementation renders PROJECT-BUTTON children; the existence of that alternate template does not mean it was active in these snapshots. [script-19.js lines 753–766, 841–880]

**Unknown.** This is DOM containment plus compiled component/template relationships, not a complete live Angular injector or component-instance graph. No debug API enumeration of component instances was performed.

**2. How PROJECT-TABLE renders notebook data**

**Confirmed — input/output contract.** D8's required signal input is publicly named `projects`. Other inputs include `projectType`, `showActions`, `showRoleAndAccess`, `isSearchResult`, `veConfig`, and `collectionContext`. Outputs are `projectSelected` and `projectRemovedFromCollection`. Its template binds the incoming array directly to Material `dataSource`; fetching and ordering belong upstream. `trackBy` derives identity from `projectId`, with an optional visual-element configuration suffix. [script-19.js lines 753–757, 766]

**Confirmed — row projection.** The normal columns are title, source count, creation time, visibility, role and actions. Title rendering chooses a publisher image or notebook emoji and falls back to an untitled label. Source count prefers the model's `qJ` count; otherwise it counts source entries whose status equals 2. Creation time uses a `twDate` pipe. The role pipe maps values to Owner, Editor, Viewer and Not shared. Per-record actions are delegated to PROJECT-ACTION-BUTTON with the project and collection context. These are frontend interpretation rules, not observations of every possible server value. [script-19.js lines 554–561, 753–766]

**Confirmed — responsive structure.** At `max-width: 599.98px`, the component selects only title and actions. Disabling role/access removes those columns; a debug branch can add diagnostic columns. H contained 96 rows with six cells each. P contained 96 rows with two cells each; metadata cells were absent from the DOM, not merely hidden from accessibility. **Inferred:** P's compact columns are consistent with the shipped narrow-layout branch; the causal viewport transition was not measured. [H/P DOM; script-19.js D8, line 753; dom-findings.md]

**Confirmed — activation paths.** The title anchor has an Angular RouterLink constructed from notebook identity. Clicking the remaining row or pressing Enter/Space emits `projectSelected`; events originating in the title anchor or actions column are excluded to avoid duplicate navigation. WELCOME-PAGE handles that output with `router.navigate(["notebook", projectId])`. [script-19.js lines 554, 561, 755, 878]

**Confirmed — filtering and ordering.** WELCOME-PAGE derives display arrays from store selectors and local state. One filter lowercases/trims the query and uses title inclusion; title ordering uses `localeCompare`; recent ordering compares metadata dates. Search-enabled branches also consume search results, so the website cannot accurately be described as entirely client-side search. All-view previews can slice sections to ten records; other views render larger collections. [script-19.js lines 508, 836, 847, 860–863]

**Confirmed — rendering extent.** All 96 rows were materialized in each observed table snapshot. **Unknown:** this does not establish that every application view avoids virtualization, or that all accounts/load paths fetch their whole library at once.

**3. Router, navigation and lazy loading**

**Confirmed — real bootstrap route configuration.** The following entries come from `Bvd`, which is passed to router providers during bootstrap. The minified loader property `nh` invokes `_.Kn(moduleId)` and returns the component after the module resolves. [script-10.js lines 7603–7607, 7747]

| Route | Module → component | Behavior |
|---|---|---|
| `/` | `Ai5g0d` → `_.KA` / WELCOME-PAGE | Dashboard |
| `/search` | same | Search guard and dashboard state |
| `/import` | same | `isImportMode` route data |
| `/discover` | same | `isDiscoverDeepLink` route data |
| `/notebook/:id` | `DR4Ugf` → `_.GA` | Notebook workspace |
| `/notebook/:id/chat`, `/notebook/:id/details` | redirect to `/notebook/:id` | These are not separate page components in this table |
| `/notebook/:id/preview` | `DR4Ugf` → `_.GA` | `isPreviewMode` route data |
| `/notebook/:notebookId/artifact/:artifactId` | `qwUEKc` → `_.EA` | Dedicated artifact route/state |
| `/notebook/:notebookId/share` | `y6EPVb` → `_.DA` | Dedicated share route/state |
| unmatched route | redirect to root | Fallback |

**Confirmed — modular loading mechanism.** `_.Kn` checks whether a module is loaded, otherwise calls a module manager's `load` and returns a promise. `_.Om`/`_.Pm` mark module registration/completion. Ai5g0d is registered in script-19, which defines the returned WELCOME-PAGE class. The router separately caches resolved lazy components and tracks in-flight loads. This is an actual deferred-load implementation, not a conclusion drawn only from filenames. [script-10.js lines 880 and near 2816; script-19.js line 506]

**Inferred — packaging.** Shared `this.default_LabsTailwindUi`, opaque module identifiers, registration wrappers and `gstatic.com/_/mss/boq-labs-tailwind/.../m=...` URLs indicate Google/Closure-style production packaging. **Unknown:** original repository directories, exact bundler/compiler commands, original class names, complete module dependency graph and package versions are not recovered.

**4. Network and the notebook-data pipeline**

**Confirmed — passive-window limit.** P observed an already-loaded dashboard for 15 seconds and recorded zero network requests. REA explicitly cannot recover traffic before attachment. That zero is an idle-window result, not proof of local-only data. N instead performed a normal dashboard reload and observed the site's resulting traffic; it did not replay any API request. [P.network; N.parameters and events]

**Confirmed — dashboard transport.** N recorded five RPC IDs sent via POST to the same-origin path `/_/LabsTailwindUi/data/batchexecute`. Mapping the IDs to explicit descriptors in the captured script yields:

| RPC ID | Shipped service method | Observation in N |
|---|---|---|
| `wXbhsf` | LabsTailwindOrchestrationService.ListRecentlyViewedProjects | request-20; request event 48, response event 83; HTTP 200 and request completion |
| `I3xc3c` | LabsTailwindOrchestrationService.GetLabels | request-19; HTTP 200 |
| `ZwVcOc` | LabsTailwindOrchestrationService.GetOrCreateAccount | request-18; HTTP 200; routine website initialization |
| `ub2Bae` | LabsTailwindOrchestrationService.ListFeaturedProjects | request-21; HTTP 200 headers, followed by `net::ERR_ABORTED`; completed response consumption is not established |
| `ozz5Z` | DasherGrowthPromotionService.FetchRecommendations | request-29; HTTP 200 |

Descriptor anchors: script-10.js lines 2136, 2199 and 2410. Service names are static identifications; URLs/statuses are observed runtime facts. Session/query values and notebook identifiers are intentionally not repeated in this report.

**Confirmed — RPC plumbing in shipped code.** The executor serializes typed request messages, adds their RPC IDs to batched entries, builds the `rpcids` and `source-path` query parameters, and dispatches through `data/batchexecute`. Responses are demultiplexed by request key, decoded using the operation's response type and resolved/rejected individually. Duplicate serialized operations can share a batch result. There is an `f.req` serialization path and a `wrb.fr` response-envelope declaration. This is a typed RPC transport layered over HTTP, rather than a visible REST resource per notebook operation. [script-10.js lines 3450–3458; character offsets 1644995 and 972461]

**Confirmed — code-defined legacy pipeline.** The initial dashboard path is traceable through these owners:

```text
WELCOME-PAGE lifecycle
  → [Sources] Do first projects fetch
  → NgRx effect → [Sources] Refresh projects
  → injected Sources Service → _.uR.R1()
  → typed wXbhsf request via ImmutableGenericDataInterface.fetch
  → typed response → x_a validation/filter → u_a project-model mapping
  → local COMMITTED metadata + project/source diff processing
  → READY/ERROR result actions → sources reducer merge by projectId
  → sources.tc selector → parent filters/sorts/section computations
  → projects input → Material table dataSource → keyed rows
```

`u_a` maps title, projectId, emoji, sources, optional notes, metadata, configuration and summary count into frontend objects, including defined fallback labels. The reducer merges incoming records with existing state rather than simply assigning a raw response directly to the table. Source state and pending local operations have explicit handling. [script-10.js lines 1371–1380, 1816–1824, 5432, 5481–5493, 6898, 6922, 6939–6942; script-19.js lines 847 and 766]

**Inferred — active path.** The observed `wXbhsf` request, its service descriptor and the R1 call chain strongly support the legacy `lrvp` data path for this dashboard load. This is correlation across runtime metadata and shipped code; no request initiator stack or live store trace was captured.

**Confirmed — alternate shipped data path.** A feature-selected `list_notebooks` path uses `rBs0R` / LabsNotebookService.ListNotebooks. It accepts filter, page size and token, requests a field mask, normalizes notebook entities, stores ordered IDs and next-page tokens, then adapts those entities into the same project-shaped presentation model. Field masks include name, display_name, emoji, create_time, last_viewed_time, access_info and is_owner; normal feed fields also include customizations, source_count and effective role. This explains why components are still named PROJECT-TABLE even when a notebook-oriented API can supply their data. [script-10.js lines 2407, 5398, 5493, 7458–7462; script-19.js lines 510, 868]

**Unknown — active alternate branch and payload details.** No `rBs0R` execution was observed. Raw RPC request/response bodies were not requested; exact wire payload values, server-side implementation, database technology and backend authorization behavior are not established. The typed client models establish frontend interpretation, not a verified backend schema.

**Confirmed — ancillary traffic.** N also recorded One Google async-data traffic, analytics/collection endpoints and `play.google.com/log`. These are distinct from the observed same-origin notebook-list RPC. Their presence does not make them notebook data sources. [N.events]

**5. State and rendering patterns**

**Confirmed — NgRx, not just a resemblance.** The source contains `@ngrx/store/init`, `__@ngrx/effects_create__` and NgRx lifecycle hooks. The store exposes select/dispatch plus a computed-signal projection; selectors are memoized. Effects orchestrate asynchronous service calls; reducers use Immer `produce`. [script-10.js lines 1506–1508, 1820, 5383–5391; character 1983997]

**Confirmed — feature-scoped state.** Route provider arrays register reducers and effects. Dashboard state includes homepagedata, notebooks, sources, labels, quota, sourcediscovery, titlebar, upsellmessaging, useraccount and welcomepage. Notebook-route providers add domains such as answers, artifacts, notes, notebookguide, mediaqueue, modeloptions and analyticsdashboard. These are recovered state registrations, not invented backend services. [script-10.js lines 7601–7603]

**Confirmed — observable/signal hybrid.** Observable store pipelines coexist with writable/computed Angular signals. The observable-to-signal adapter subscribes and installs destroy-time unsubscription. WELCOME-PAGE uses signals for local collection/mode state and derived arrays; Material consumes their current values. Scoped `_nghost-*`/`_ngcontent-*` attributes and matching compiled component styles confirm component-scoped rendering output. [script-10.js line 819; script-19.js lines 841–868; H/P DOM]

**Confirmed — shipped incremental loading.** The newer feed has INITIAL/LOADING/READY/ERROR states, separate load-more state and next-page tokens. An IntersectionObserver watches `feedScrollSentinel` with a 200px root margin and dispatches Load More Feed. A background catalog can support title ordering; hydration batches remove already-loaded/in-flight IDs and request up to 100 notebooks per batch. **Unknown:** these mechanisms were not observed executing in the current legacy dashboard flow. [script-19.js line 865; script-10.js lines 7458 onward; project-table-findings.md]

**Confirmed/unknown — additional cache.** A query-cache implementation keyed by query hash and query/mutation defaults exists in the base bundle. Its role in the observed notebook-list load and its package identity remain unknown; it is not labeled TanStack merely from API resemblance. [script-10.js character 4562017 and bootstrap]


**Workspace verification: the notebook page behind the dashboard**

| Reference | Local artifact / Evidence ID | What it establishes |
|---|---|---|
| WN | [workspace-network.json](workspace-network.json), `ev_72634b052780a584fb534010287f816c36652175b8054cb7542260979650351c` | Normal navigation to an existing captured notebook URL; script and RPC requests |
| WP | [workspace-page.json](workspace-page.json), `ev_f0a32987eac5567900189ca4833a813b71a559da483df8b2fee89c7d5a005333` | Workspace DOM and loaded script sources, 20:22:42–20:22:43 UTC |
| R | [return-dashboard.json](return-dashboard.json), `ev_db65c37dbc005fe2a1c6437bef997d9f4fac7e37c3f24df4b9d8062e08ef860a` | Successful return to https://notebook.google.com/ and disconnection |

**Confirmed — navigation evidence and its limits.** The attempted dashboard-link click timed out; [open-network.json](open-network.json), `ev_7694429f420ed5f1599a64d85280bbd4c60b41f99ee7403d5df863842eaf6223`, records that failure. P2 still showed the dashboard. WN then navigated directly to one existing notebook URL retained in P2 and completed its settle step. Thus runtime evidence confirms deep-link activation; the click-to-router path is confirmed statically, not by a successful click recording.

**Confirmed — lazy workspace code.** WN requested `DR4Ugf`; WP retained its script source. [workspace-script-6.js](workspace-script-6.js) has 5,098,930 UTF-8 bytes and SHA-256 `0b223939e998c7f5bc1c6a9256345e73cc3beca6f85f21aa58871b95b1201112`, verified against REA's artifact digest. The base `_b` digest matches the earlier dashboard capture. This establishes that the notebook route adds a substantial feature bundle while sharing the same base application build. Smaller workspace-associated chunks include `lk9Rob` and `VsujZd`; their mere presence does not identify every feature they own. [WN script events; WP scripts; workspace-scripts-manifest.json]

**Confirmed — rendered workspace hierarchy.** WP's DOM contains the following relationships; wrappers are abbreviated and numbers are WP node indices:

```text
LABS-TAILWIND-ROOT #210
└─ DIV #211
   ├─ ROUTER-OUTLET #212
   └─ NOTEBOOK #213
      ├─ NOTEBOOK-HEADER #216
      │  └─ PAGE-HEADER #218
      │     ├─ LABS-TAILWIND-LOGO
      │     ├─ EDITABLE-PROJECT-TITLE
      │     ├─ SHARE-BUTTON
      │     └─ TITLE-BAR-SETTINGS
      ├─ TAB-SWITCHER #365
      └─ main layout #377
         ├─ SOURCE-PICKER #382
         │  └─ SOURCE-DISCOVERY-QUERY-BOX #423
         ├─ CHAT-PANEL #924
         │  ├─ CHAT-PANEL-HEADER #936
         │  ├─ CHAT-MESSAGE instances
         │  └─ OMNIBAR #3398 → QUERY-BOX #3403 → TOOLSETS-MENU
         └─ STUDIO-PANEL #3470
            ├─ BASIC-CREATE-ARTIFACT-BUTTON instances
            └─ ARTIFACT-LIBRARY #3768 → ARTIFACT-LIBRARY-ITEM instances
```

**Confirmed — component inventory detail.** NOTEBOOK and OMNIBAR are unhyphenated component hosts; a search limited to hyphenated tags would miss them. These panels coexist in the DOM, but this snapshot alone does not establish simultaneous viewport visibility. The shared PAGE-HEADER implementation is reused under NOTEBOOK-HEADER. [WP.dom; workspace-dom-findings.md]

**Confirmed — answer rendering structure.** One captured CHAT-MESSAGE contains `MAT-CARD → MAT-CARD-CONTENT → LABS-TAILWIND-DOC-VIEWER → ELEMENT-LIST-RENDERER`. That renderer contains repeated `LABS-TAILWIND-STRUCTURAL-ELEMENT-VIEW-V2` hosts; this snapshot has nineteen paragraph views and three rule-rendering views in that subtree. Message actions and follow-up suggestions are separate descendants outside that document subtree. **Inferred:** the frontend renders structured document elements through reusable components. **Unknown:** where markdown parsing occurs, the exact transport representation, and streaming behavior were not traced. A component named THINKING-CHAIN-VIEW does not establish what internal model reasoning, if any, is exposed. [WP nodes 1316–1327 and descendants; workspace-dom-findings.md]

**Confirmed — route identity drives state loading.** The workspace class `_.GA` inherits an `id` signal input through `E7 → mnf`. The base reacts to that input and dispatches `[Sources] Fetch project` and `[Sources] Set active project`. The global fetch effect invokes the selected provider's `VJ` method. The router binder combines route parameters/data, matches declared component inputs and sets them; bootstrap installs that binder. This connects `notebook/:id` to the notebook fetch lifecycle, while the observed `rLM1Ne` / GetProject request corroborates actual retrieval. [workspace-script-6.js lines 6431, 6479–6492; script-10.js lines 2803–2805, characters 3675137, 4105400, 4115402, 4577691; WN]

**Confirmed — local panel state and shared domain state have separate owners.** NOTEBOOK provides a local NgRx ComponentStore (`_.jZ`) and consumes global NgRx state. The local store controls panel modes; source content switches between SOURCE-PICKER, SOURCE-VIEWER and SOURCE-DISCOVERY-DETAILED-VIEW. The root composes the chat and studio panels, handles responsive Sources/Chat/Studio tabs with `preserveContent`, and computes draggable splitter widths. Those panel changes are internal workspace state, whereas dashboard/workspace activation belongs to Angular Router. [workspace-script-6.js lines 1167–1175, 5397, 5409–5413, 6479–6504; workspace-code-findings.md]

**Confirmed — workspace data requests.** WN observed additional same-origin batchexecute requests. Their RPC IDs map to these shipped descriptors:

| ID | Service method | Runtime support |
|---|---|---|
| `rLM1Ne` | LabsTailwindOrchestrationService.GetProject | request-29; events 68/156/169: request, HTTP 200, finished |
| `hPTbtc` | LabsTailwindOrchestrationService.ListChatSessions | request-30; HTTP 200 |
| `JFMDGd` | LabsTailwindSharingService.GetProjectDetails | request-31; HTTP 200 |
| `khqZz` | LabsTailwindOrchestrationService.ListChatTurns | request-48; HTTP 200 headers followed by abort |
| `gArtLc` | LabsTailwindOrchestrationService.ListArtifacts | request-60 and later request-77; HTTP 200 |
| `cFji9` | LabsTailwindOrchestrationService.GetNotes | request-62; HTTP 200 |
| `e3bVqc` | LabsTailwindOrchestrationService.ListDiscoverSourcesJob | request-34; HTTP 200 |
| `EylDcb` | LabsTailwindOrchestrationService.ListQuotaSummary | observed repeatedly; later request-79 has an abort after 200 headers |

**Inferred — service decomposition visible to the frontend.** Workspace initialization obtains project state, sharing details, chat history, notes, artifacts and quota through distinct operations, then presents them in coordinated panels. The observed request set supports this division; it does not prove that each panel independently owns its HTTP request or that these operations correspond one-to-one with backend microservices. Descriptors are in script-10.js lines 2199, 2410 and 5481. Raw response values were not captured.

**Confirmed — automatic page effects.** Opening the workspace also caused the website itself to send `vB2zic` / RecordNotebookEntrySource and `VfAZjd` / GenerateNotebookGuide (HTTP 200 recorded). No generation, editing, upload or deletion control was invoked by the investigation. **Unknown:** the server-side effects of these automatic initialization calls were not inspected; this report therefore does not claim that simply viewing the page caused zero backend state changes. [WN events 74/228 and 100/163; script-10.js lines 2199, 2407]

**Confirmed — additional shipped dependencies.** DR4Ugf contains the literal NgRx ComponentStore initial-state token, ProseMirror implementation/diagnostics, and KaTeX-related styles plus a formula-module dependency check. The base contains explicit Immer integration and Shaka media classes/exports. **Unknown:** this does not prove that all those libraries were exercised by the captured notebook, nor establish their exact versions. In particular, KaTeX-related integration code alone does not establish that the KaTeX runtime was loaded. [workspace-script-6.js lines 1167, 1550, 2264, 3953; script-10.js characters 1983997 and 2289021]

**Confirmed — final browser state and collection limits.** R records the final dashboard URL and external-browser disconnection. WP excluded a cross-origin frame, nineteen disallowed-origin scripts and one unattributed script; no accessibility text was selected for the notebook capture. WN recorded 80 requests with zero dropped events but retains REA's overall incomplete-events flag. Notebook titles, source text, messages and credential values are not reproduced in this report.

**6. Limits and reproducibility**

**Confirmed — bounded coverage.** P retained 24 scripts but still excluded 19 disallowed-origin scripts and one cross-origin DOM frame. No complete website inventory is claimed. It captured sources already loaded by the browser, without fetching source maps. B1/B2's source-map results were `not_requested` despite fetch intent, so they provide no recovered original sources.

N recorded 55 requests and 55 response events, with 53 finished and two failed requests, zero dropped events and no listed transaction omissions. REA nevertheless marks overall scenario completeness as incomplete with events missing; that flag is preserved here, rather than promoted to a complete network census. HTTP status alone does not prove application-level success or complete body consumption. Scenario observations have no initiator stacks.

The investigation used local REA CLI operations because REA MCP tools were not exposed in this session. REA-owned CLI processes exited; attached-browser captures report disconnection from the external browser rather than browser termination. All captures remained local. No authenticated requests were replayed. No notebook editing, creation, deletion, upload or generation control was invoked. Ordinary page initialization executes the website's own requests, including the automatically observed guide and entry-recording calls described above.

Supporting offline ledgers: [DOM comparison](dom-findings.md), [PROJECT-TABLE and data flow](project-table-findings.md), [routing and state](routing-findings.md), [workspace DOM](workspace-dom-findings.md), [workspace code](workspace-code-findings.md). Their source positions are zero-based Unicode character offsets, not byte offsets; file line references are one-based.
