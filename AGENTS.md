# AGENTS.md

Guide for AI coding agents working in this repository. Read it before changing code. It covers what the product is, how the code is laid out, how a request flows end to end, the UI system, pricing rules, testing, and how branches deploy.

Facts here were checked against the code on `release/2026.10` (October 2026) and `release/2026.11.17` (November 2026; §17). When something here and the code disagree, the code wins; fix this file in the same change.

---

## 1. What this is

An AI travel agent for **GujjuTours** (supplier platform: ActivityLinker). It sells worldwide since Nov 2026 (any city the supplier knows); Dubai keeps its curated data (areas, attractions, airport zones, hotel list). See §17. A customer chats ("3 nights in Dubai for 2 in November") and the agent searches live supplier inventory (flights, hotels, tours, transfers, restaurants, visas, packages), quotes prices in INR, builds day-by-day itineraries and PDF quotes.

Pieces:

| Piece | Where | Runs as |
|---|---|---|
| Booking engine: supplier HTTP calls, parsers, pricing, business rules | root `*.py`, `booking_api/`, `mcp_tools/` | library |
| LangGraph ReAct agent | `agent.py`, `agent_tools.py`, `prompts/` | library |
| Chat API (Next.js backend, Postgres) | `api/`, `migrations/` | `uvicorn api.main:app` |
| Web chat UI | `web/` (Next.js 15) | `npm run dev` / `start` |
| Streamlit surface (older chat UI, still live) | `surfaces/streamlit_app.py` | `streamlit run` |
| WhatsApp surface (Twilio) | `surfaces/whatsapp_app.py` | `uvicorn` |
| Voice (Vapi / LiveKit) | `voice_service.py`, `voice_livekit.py`, `surfaces/voice_app.py` | `uvicorn` / worker |
| MCP server | `surfaces/mcp_server.py` | `python -m surfaces.mcp_server` |

The current product focus is the **web UI + chat API** pair.

---

## 2. Commands

### Python (run from the repo root)

- Setup: `python3.12 -m venv venv`, activate (`venv\Scripts\activate` on Windows, `source venv/bin/activate` elsewhere), then `pip install -r requirements.txt`. `requirements.txt` has exact pins plus `psycopg[binary,pool]` and `langgraph-checkpoint-postgres`, which the chat API needs and which `pip install -e ".[dev]"` does NOT install. LiveKit worker: also `pip install -r requirements.livekit.txt`.
- The local venv folder in this checkout is `venv/` (not `.venv`). Always run Python through it (`venv/Scripts/python.exe` on Windows); the system Python lacks the dependencies.
- Tests: `pytest`. Config is in `pyproject.toml` `[tool.pytest.ini_options]` (testpaths `tests`, `-ra --strict-markers -v`). There is no `pytest.ini`.
  - One file: `pytest tests/test_core.py`. One test: `pytest tests/test_core.py -k "name"`.
  - The full suite (~880 tests, ~50 files) takes over an hour on this machine because some tests still hit FX code paths (see §11). For a change, run the files that cover it.
- Lint / format: `ruff check .`, `ruff format --check .`, `ruff format .`.
- Types: `mypy .` (pre-commit excludes `tests/` and `scripts/`).
- Pre-commit: `pre-commit install`, `pre-commit run --all-files` (large files > 500 KB, ruff format, ruff --fix, mypy, detect-secrets with `.secrets.baseline`).

### Services

- Chat API: `uvicorn api.main:app --reload --port 8000`. This machine usually runs it on **8010** (`--host 127.0.0.1 --port 8010`) because Docker holds 8000.
- Web UI: `cd web && npm install && npm run dev` (http://localhost:3000). Point it at the API with `API_PROXY_TARGET=http://127.0.0.1:8010` when the API is not on 8000.
- Streamlit: `streamlit run surfaces/streamlit_app.py`.
- WhatsApp: `uvicorn surfaces.whatsapp_app:app --reload --port 8000`.
- MCP server: `python -m surfaces.mcp_server`.
- Voice (Vapi webhook, production): `uvicorn voice_service:app --port 8100`. Voice bridge for the separate voice layer: `uvicorn surfaces.voice_app:app --port 8100` (see `docs/voice_test_runbook.md`). LiveKit worker: `python voice_livekit.py start`.
- Local Postgres: Docker container `gt_pg`, host port 55433. Use `127.0.0.1`, **not** `localhost`, in `DATABASE_URL`: on this machine `localhost` resolves to IPv6 first and the Docker IPv6 forward stalls ~30 s per connection, which makes boot-time migrations time out.
- Health: `curl http://127.0.0.1:8010/health` (DB-free by design) and `/health/db` (Postgres + table list).

### Web (`cd web`)

- `npm run dev`, `npm run build`, `npm start` (`next start -p ${PORT:-3000}`).
- `npm test` (Vitest, node env, pure TS), `npm run typecheck` (`tsc --noEmit`), `npm run lint` (not configured yet; it opens the Next ESLint setup prompt).
- `NEXT_PUBLIC_*` values are inlined at build time: changing one needs a rebuild/restart, not just an API restart.

### Scripts

- `python -m scripts.diagnose_apis` (`--quick`, `--only flight,hotel`): live supplier endpoint health.
- `python -m scripts.refresh_test_fixtures`, `python -m scripts.build_contract_fixtures` (writes `fixtures/contract/*.json`).
- `python -m scripts.grade_benchmarks`, `scripts.eval_agent`, `scripts.eval_journey`, `scripts.audit_apis`, `scripts.sample_all_apis`, `scripts.validate_against_samples`, `scripts/compare_flight_prices.ps1`.

---

## 3. Repository layout

```
core.py                  domain models, TripPlannerError hierarchy, to_inr / format_inr; imports nothing internal
settings.py              lazy @lru_cache pydantic-settings groups (Booking, Llm, Twilio, State, Currency,
                         Pricing, Http, Geo, Restaurant) + clear_all_caches()
llm.py                   build_llm(): anthropic | openrouter | selfhosted
parsers.py               every supplier response parser, data-quality filters, hotel_image_urls,
                         tenant-media URL rewrite (_TENANT_MEDIA)
rules.py                 business rules, normalize_reply, injection guard, set_conversation_text (ContextVar)
branding.py              white-label company (name, logo, phone, email) from the company-data API; current()/set_current(); stdlib + requests only (§17.4)
reference_data_loader.py reads reference_data/cities.json and reference_data/hotels/dubai.json
fx.py                    rates of exchange: live_rate_map, convert_supplier_price, _roe_pair
geo.py, text_match.py, scheduling.py, flight_cache.py, lead_scoring.py
itinerary_pdf.py, itinerary_store.py   PDF quotes (written to ITINERARY_DIR, default itineraries/)
contracts.py             typed tool-result envelope (see §6); mirrored in web/src/lib/contract.ts
agent.py                 LangGraph agent, streaming, guards, option extraction (§5)
agent_tools.py           plain tools + registry: _build_all_tools(), ALL_TOOLS, tools_for_surface()
voice_service.py, voice_livekit.py, livekit_config.py   voice stack
booking_api/             endpoints.py (call_* per supplier endpoint), headers.py, http_client.py
mcp_tools/               one module per tool, registered on the FastMCP instance in server.py (§4)
surfaces/                streamlit_app.py, whatsapp_app.py, voice_app.py, mcp_server.py, ui_theme.py
api/                     chat API: main.py, db.py, auth.py, repository.py
migrations/              001..006 *.sql, run on chat-API boot (root folder, not api/migrations)
prompts/                 system_prompt_v1/v2/v3.md, system_prompt_voice.md, whatsapp_addendum.md
scripts/                 diagnostics, fixtures, evals (above)
tests/                   pytest suite; tests/fixtures/ holds recorded supplier responses
fixtures/contract/       contract fixtures per kind (generated)
data/samples/, data_samples/   sample supplier / lead JSON
reference_data/          cities and Dubai hotels reference data
assets/                  PDF letterhead; template/Template.docx is the report template
docs/                    see §15
web/                     Next.js app (§9, §10)
railway*.toml, nixpacks.toml, deploy.sh   deployment (§14)
```

Generated and local-only (gitignored, never commit): `.env`, `railway-env*.txt` (contain live secrets: never print or paste them), `whatsapp_state.db*`, `benchmark_results.xlsx` (written by the turn logger), `itineraries/`, `*.log`, `venv/`.

`surfaces/README.md` ("12 tools") and `prompts/README.md` (v1 only) are stale.

### Architecture boundaries

- Strict top-down imports: `surfaces/` → `agent.py` + `agent_tools.py` → `mcp_tools/` + `booking_api/` → `parsers.py` + `rules.py` + `reference_data_loader.py` + `llm.py` → `settings.py` → `core.py`. Lower layers never import higher ones; `core.py` imports nothing project-internal.
- `api/` and `web/` are the chat stack. `surfaces/streamlit_app.py` stays working and separate; do not break it when changing shared code (it relies on the "Here are the top X ..." reply phrase via `CARD_TRIGGER_RE`).
- All errors inherit from `TripPlannerError` (`core.py`).

---

## 4. Tools (`mcp_tools/` and `agent_tools.py`)

Each `mcp_tools/<name>.py` defines an `_impl` and registers it with `mcp.tool(name=...)`. `agent_tools._build_all_tools()` (≈ line 1233) collects them plus agent-only tools; `tools_for_surface(surface)` filters per surface (voice drops `display_options_tool`, `build_trip_schedule_tool`, `generate_itinerary_pdf_tool`; WhatsApp drops the two UI tools). Every tool is wrapped by `_split_for_ui` → `ui_payload.wrap_tool` (§6).

| Kind | Tool name(s) | Notes |
|---|---|---|
| Flights | `search_flights`, `get_flight_details` | max 9 passengers (supplier rejects more); details need `conversationId` |
| Hotels | `search_hotels` (prices EVERY property in the city: `booking_api.city_hotel_catalogue` (GetStaticDataByCity, 4,510 Dubai IDs with `Category` + stars) filtered by stars (strict, unrated left out) and `property_type` (hotel, apartment, aparthotel, hostel, villa, resort), priced 200 IDs per call in parallel by `call_hotel_availability_many` (~6.5 s for the whole city), cheapest first; `refundable_only` keeps hotels whose shown (cheapest) rate has free cancellation, as the website's filter does; `area=` filter; results carry `property_type`, `stars` from each hotel's static record and `area`/`district` resolved from its address via `reference_data/dubai_areas.json`; the airport-transfer `next_step` only when the customer asked for a transfer); static content: `lookup_hotel_city`, `list_city_hotels`, `get_hotel_info`, `get_hotel_description`, `get_hotel_reviews` | static content uses the hotels-only token; 9 rooms / 30 nights / 2 children (age 1-12) max |
| Tours | `search_tours` (`theme=` adventure / romantic / family / culture / water / food, matched on the supplier's tour category via `reference_data/tour_themes.json`; `enrich=False` skips the slot and transfer fan-out), `get_tour_details`, `get_tour_timeslots`, `get_tour_options` (agent-only) | party totals per transfer type; `tour_pricing.py` |
| Transfers | `search_airport_transfer` (module `search_transfers.py`; was `search_airport_transfer_dubai`, the old name still maps), `get_transfer_details` | any city's main airport from `airports.json`; hotel name alone resolves coordinates |
| Restaurants | `search_restaurants`, `get_restaurant_details` | only ~9 Dubai restaurants, all veg; `restaurant_catalog.py` |
| Visa | `get_visa_info`, `list_visa_countries` | Indian nationality uses supplier id 245. Every quoted price and its visa name go to `quote_registry` (`remember`, `remember_label`). Returns `refund_policy`, `track_times` (website wording), `party_totals`, and a `timeline` (working days to travel, which track fits) |
| Packages | `list_packages`, `get_package_details` | live price built like the website (`package_pricing.py`, see §8); `list_packages` prices the first 8 matching the nights asked |
| Lookup / FX | `lookup_entity` (public autocomplete), `get_exchange_rate`, `get_distance` (how far / how long between two places: airports from airports.json, hotels and landmarks via `geo.locate_place`, Dubai attractions table as fallback; straight-line km plus a labelled road and drive-time estimate; no dates) | |
| Package maths | `plan_itinerary_tool` (needs `adults`; tours carry `date`; `flight_fare_ref`; `fill_days` fills each day with priced tours; adds airport pickup/drop-off, visa and meals; returns `package_lines`; pricing helpers in `mcp_tools/plan_pricing.py`), `cancellation_breakdown_tool` (refund full/none/partial) | |
| Helpers | `result_cache.py`, `ui_payload.py`, `tour_pricing.py`, `quote_registry.py` (prices quoted per conversation; a transfer total must have been quoted) | |

`surfaces/mcp_server.py` does not import `lookup_entity`, `get_tour_timeslots` or `list_visa_countries`.

**Adding a tool:** `call_<thing>()` in `booking_api/endpoints.py` → model in `core.py` → `parse_<thing>_response()` in `parsers.py` → `mcp_tools/<thing>.py` → register in `agent_tools._build_all_tools()` → tests + fixtures → mention it in the active prompt if the model must know when to use it (`tests/test_prompt_tool_names.py` checks names). If it returns options for cards, add the kind to the web card system (§10).

**Adding a surface:** one file in `surfaces/`, call `build_react_agent(surface="<name>")`.

---

## 5. The agent (`agent.py`)

- **Prompt:** `SYSTEM_PROMPT_VERSION` (read at import, default `v3` → `prompts/system_prompt_v3.md`). `load_system_prompt` appends the IST date, a current-year rule and the surface name; voice adds `system_prompt_voice.md`, WhatsApp adds `whatsapp_addendum.md`. The v3 prompt has a ~3,000-token cap enforced by tests; trim before adding.
- **`build_react_agent(surface)`:** `max_tokens` 300 for voice, 2600 otherwise. `create_react_agent` with:
  - `ParallelToolNode` (runs tool calls concurrently, recovers malformed tool names),
  - `pre_model_hook=_supersede_earlier_searches` (stubs old restaurant results),
  - `post_model_hook=_split_concatenated_args` → `repair_inline_tool_call` (tool calls written as text), `{..}{..}` arg splitting, `_drop_repeated_failures`,
  - checkpointer: memory by default, `build_postgres_checkpoint` (chat API) or `build_sqlite_checkpoint` (WhatsApp).
- **Recursion limit:** 33 for chat (`_STEPS_PER_TOOL_ROUND * PLAN_TOOL_ROUNDS + 1`, 8 tool rounds; a built package needs 6+), 25 for voice.
- **Streaming:** `stream_and_log` returns a `StreamResult` (`text`, `messages`, `tool_event_log`, `latency_seconds`, `on_update` callback fired after every update chunk, `.response`). Stream modes `messages` + `updates`. `on_update` is how the chat API emits live tool steps.
- **Guards** (both paths): injection guard, malformed-args repair, empty-turn and unfulfilled-promise nudges (a lookup offered on the customer's answer is not a broken promise, and neither is a reply whose last sentence is a question: "Would you like me to try checking the flights again...?" was answered twice), `_apply_reply_guards` (invented results, fake PDF links, claiming an unbuilt PDF, visa guarantees removed and the tight-timeline note added, a missing visa party total added).
- **`_customer_part`** strips stacked leading `[system]` blocks the API prepends (mode, regenerate, memory) so rules see only the customer's words.
- **`extract_all_search_options`** returns the latest result **per kind** (one card group per kind), resolved through `ui_payload.full_result`.

---

## 6. Tool results: contract and the slim/full split

- **`contracts.py`** defines the target envelope (`ToolResult`: `ref`, `kind`, `summary_md`, `rows` ≤ 5, `facts`, `more`, `degraded`, `suggest` ≤ 3, `error`; `Row`, `ItemDetail`, `PriceBasis`), all `extra="forbid"`. TS mirror: `web/src/lib/contract.ts`, kept in step by `tests/test_contracts.py::test_typescript_mirror_is_in_step` (run it after changing either). Design rule: new behaviour means new values in existing fields, never new fields.
- **Reality today:** the contract is not enforced at runtime. Live tools return plain dicts with an `options` list; tours also use `price_basis` values `per_unit` and `party_total`, which are not in `PriceBasis`. Do not assume a live result validates against `ToolResult`.
- **`mcp_tools/ui_payload.py`:** the model gets a slim copy, the UI gets everything.
  - `split()` stores a deep copy of any result with a non-empty `options` list (in memory, TTL 3600 s, max 500) and returns a slim copy with `ui_ref` + `ui_note`.
  - Slim drops `image_url`, `image_urls`, `dish_photos`, `airline_logo`, `unique_key`, and `documents` / `opening_hours` / `meal_timings` when their short `*_display` form exists. Names, ids, prices, policies stay, so the model can answer about any card.
  - `full_result()` resolves `ui_ref` (falls back to the slim copy). The chat API stores the full items with the message, so cards survive reloads although the store is in memory.
  - `UI_NOTE` tells the model cards show per-person prices and that its reply must quote the party total from the result, never compute it.

---

## 7. Chat API (`api/`)

`api/main.py` (FastAPI), `api/db.py` (psycopg pool 1-10, `run_migrations`, loads `.env` with `override=False`), `api/auth.py` (PBKDF2 390k rounds, HMAC-signed `gt_session` cookie, 30-day TTL), `api/repository.py` (all SQL).

**Endpoints**

| Method | Path | Purpose |
|---|---|---|
| GET | `/health`, `/health/db` | liveness (no DB) / Postgres + tables |
| GET | `/itinerary/{id}.pdf` | generated PDF (public) |
| GET | `/branding`, `/branding/logo?v=` | white-label name, phone, email, logo (public; §17.4) |
| POST | `/auth/register` (201), `/auth/login`, `/auth/logout` (204) | `register` takes `first_name`, `last_name` and signs in |
| GET/PATCH | `/auth/me` | current user; PATCH updates names |
| GET/PATCH | `/me/preferences` | `origin_city`, `usual_party_size`, `diet`, `nationality` ↔ `user_memory.facts` (empty value clears) |
| GET/POST | `/chat/sessions`; PATCH/DELETE `/chat/sessions/{id}` | ordered by `updated_at DESC`; PATCH takes `title` and/or `pinned` |
| GET | `/me/saved-cards`; PUT/DELETE `/me/saved-cards/{card_id}` | hearted cards per account (`saved_cards`, ≤ 50, PUT body `{kind, item}`) |
| GET/PATCH | `/me/settings` | `{theme, sidebar_collapsed}` in `users.ui_settings` |
| GET | `/chat/sessions/{id}/messages` | includes `options` and `feedback` |
| GET | `/chat/sessions/{id}/status` → `{busy}`; POST `.../cancel` (204) | detached turns |
| POST | `/chat/messages/{id}/feedback` | `up`/`down`/null → 1/-1/NULL |
| GET | `/chat/messages/{id}/tool-calls` | the tool calls behind a reply (args, results); owner only |
| GET | `/tours/{tour_id}/options/{option_id}/details?supplier_id=` | tour option detail for the panel |
| GET | `/tours/{tour_id}/images` | every photo of a tour for the panel gallery (`mcp_tools/tour_gallery.py`, cached 6 h) |
| POST | `/chat/stream` | SSE turn: `{session_id, message, mode: "ask"|"plan", regenerate}` |

**SSE events** (`_turn_events`): `start`; `token {text}`; `tool {id,name,input,status:"running"}` then `{id,name,output:{count|error},status:"done"}`; `error {message}`; `options {kind,items}` (kind is plural, or `suggestions` / `itinerary_pdf` / `itinerary`: the planned trip, sent first); `done {message_id,content}`.

**Turn mechanics**

- Turns run detached from the HTTP connection: `_RUNNING` maps session id → asyncio Task; `_stream_turn` relays events from it. Closing the tab or switching chats does not stop the turn; the UI polls `/status`. A second stream for a busy session returns 409. Cancel saves nothing. Single-process only.
- `mode=plan` prepends `_MODE_CONTEXT["plan"]`. `regenerate` deletes the last reply and prepends `_REGENERATE_CONTEXT`. Remembered facts are prepended on the first user message only; `_extract_facts` learns facts from customer messages.
- Follow-up chips: `_FOLLOW_UPS` per kind, saved with the message as an options group `kind="suggestions"`.
- Agent is built lazily with `surface="streamlit"` and the Postgres checkpointer.
- Cookies: `samesite=none; secure` when `COOKIE_SECURE` is set, or unset and `CORS_ORIGINS` contains https; otherwise `lax`. `CORS_ORIGINS` must list exact origins (e.g. `http://localhost:3000`), never `*`.
- Boot logs (does not raise) a missing `SESSION_SECRET` or a failed migration, so `/health` stays green: check logs or `/health/db`.

**Migrations** (`migrations/`, idempotent SQL, no version table): `001_init` (users, chat_sessions, chat_messages, user_memory), `002_message_options`, `003_accounts` (names, session_epoch), `004_turns`, `005_artifacts_and_trip_state` (column `trip_window`; `window` is reserved), `006_message_feedback`, `007_user_saved_pins_settings` (`chat_sessions.pinned`, `saved_cards`, `users.ui_settings`), `008_itinerary_pdfs` (PDF bytes per chat), `009_search_log` (`search_log`, `admin_audit`; see §17.2), `010_branding` (one row: last good company data incl. logo bytes; §17.4). Add new ones as `011_*.sql`, written to be re-runnable.

**Data ownership (no leaks).** Every query that touches account data puts `user_id` in its WHERE clause (or joins through `chat_sessions.user_id`), so a missing check returns nothing rather than someone else's row; by-id endpoints return 404 for another account's ids. Where data lives:

| Data | Store |
|---|---|
| Account, names | `users` |
| Chats, pinned flag | `chat_sessions` |
| Messages, the cards (full option items) behind each reply, feedback, tool calls | `chat_messages` |
| Travel preferences and facts the agent remembers | `user_memory.facts` |
| Saved (hearted) cards | `saved_cards` |
| Theme, sidebar collapsed | `users.ui_settings` |
| Agent working state | LangGraph checkpoint tables, keyed by the session's unique `thread_id` |
| White-label company data (last good answer, logo bytes, last check, last error) | `branding` (one row, id 1) |
| Itinerary PDFs | files under `ITINERARY_DIR` plus a copy in `itinerary_pdfs` (saved when the turn that built them is saved; the API disk is wiped on every Railway deploy), served at `/itinerary/{id}.pdf` by unguessable id (public by design), disk first then the database |

The browser keeps no account data. `localStorage` holds only the theme as a first-paint cache (`theme-pref`) and the last open chat id (used only if it is in the signed-in account's own list). Never add account data to `localStorage`; add a column or table and an owner-scoped endpoint. In-process state that tools keep between calls must be keyed by conversation (`rules.current_thread()`), never module-global: `agent_tools._LAST_PLANS` is the example.

`artifacts`, `trip_state` and `turns` (migrations 004, 005) are created but not yet used by any code.

---

## 8. Pricing and currency (read before touching any price)

- Supplier prices are AED-based. `fx.convert_supplier_price`: same currency as the account → `price / buyingROE`, otherwise `price * sellingROE`. Cache the ROE pair (`fx._roe_pair`); never hardcode rates. INR rounds to 0 places unless `places` is passed (tours use 2).
- Website and chatbot prices are identical since 2026-10-15 (the client removed the 5% flight markup). Price differences versus the website come from the supplier `rateCategory`, not ROE.
- Visa: `convert_supplier_price(price)` = price / buyingROE, service fee included, kept to 2 places (the website shows ₹7,753.36); Indian nationality is supplier id 245.
- **Field names by kind** (the UI reads these):
  - Flights: `price_inr` (whole party), `price_per_adult_inr`, `base_fare_inr`, `total_tax_inr`.
  - Hotels: `price_inr` (all rooms, whole stay), `per_night_inr`, `property_type`; rooms carry `price_inr`, `per_night_inr`, `price_display`.
  - Tours: `price_per_adult_inr`; `party_total_display` per option and `party_totals_markdown` for the reply; variants have `prices` / `transfer_prices` with `total_inr`, `total_display`, `per_person_display`, `priced_for_pax`.
  - Transfers: `price_inr` (vehicle total), `per_person_inr` for shared.
  - Visa: `price_per_person_inr`, `child_price_inr`.
  - Restaurants: `price_per_adult_inr`; dishes `adult_price_inr`, `child_price_inr`.
  - Packages: `price_inr` (party total), `price_per_person_inr`, `pricing_available`, `package_lines` (hotel + each tour/transfer with `price_inr`), `unpriced_parts`.
- **Package price = the website's:** the supplier's packagerate answers empty lists and packagestaticdata has only day titles, so `mcp_tools/package_pricing.py` reads the parts from the package's gujjutours.com page (`itineraryServices`, `packageHotels`; URL `/en/holidays/{country}-{id}/{city}-{id}/{name}-{id}`) and prices them as the website's browser does: first available hotel in priority order via B2C `packagehotelv1` (whole stay, AED) + each service's optionRate `rate` asked for the WHOLE PARTY (adults + child ages; since Nov 2026 the website asks for its party, it asked for one adult in October) (or one unit for transfer type 4; adult + unit when the option's `restrictedRateType` lists "Unit"; private with a vehicle id when the band has one; supplier id from the option list), optional parts included, an unpriceable part left out and named; total converted once (AED → INR × sellingROE), per person from the unrounded total. Verified to the paisa on 10 Dubai packages on 2026-10-16. Verified again 17 Nov 2026: Dubai package 3, 2 adults, 24 Nov = Rs 34,604.99 on both.
- **Flight fares are AED-based whatever their label** (`parsers._flight_to_inr`): a row labelled anything but INR converts at `rates["AED"]` (the live sellingROE), as gujjutours.com does. Around 20 Nov 2026 our account's fares changed label from AED to USD with the amounts still AED-based; read as dollars (x 97.5) HYD-DXB Emirates 1999.35 showed ~Rs 1.95 lakh against the website's Rs 50,949.85 (= 1999.35 x 25.4832, checked 23 Nov 2026). The Rs 8,000 whole-party floor now applies to INR-labelled fares only (a real HYD-BOM one-way is Rs 6,847.80).
- **An INR label on a flight fare is checked against the fare's own code** (`parsers._flight_fare_currency`): Techno_Flight rows carry the supplier's source fare inside `fareSourceCode` (base64, double-dollar separated, `suppItinTotalFare.TotalFare.Amount`). Since Nov 2026 their visible amount is AED labelled "INR" (HYD-PEK Thai TG330+TG668+CA1340: 24,150.20 "INR", code Rs 5,48,452; Cathay CX672+CX386: 3,228.26 against Rs 73,314; ratio ~22.7 every row), and we showed Rs 24,150 for a Rs 5.5 lakh fare. When the code's total is 5x or more the amount, the amount is converted as AED (x sellingROE); when they agree (October fixtures, 84,296 = 84,296) the INR label stands. Techno's Cathay then comes to Rs 82,266 next to the main source's Rs 80,185.55 for the same flights.
- **A refused flight search is not "no fares"**: HTTP 401/403 from `/api/Flight/search` (a `BOOKING_TOKEN` without flight access) returns `supplier_errors` with `search_flights.ACCESS_DENIED` and tells the model fares are temporarily unavailable; it used to be swallowed and every route read "No economy fares were found" (production, 23 Nov 2026). It is logged at ERROR.
- **optionRate needs `isCache: false`:** without it the supplier answers from a rate cache (Desert Safari 30647 private: AED 474.10 vs the live 914.10 the website shows).
- **Per-vehicle tours:** a list row with `tourRateTypeId` "11" is sold per vehicle (airport pickup / drop-off): `sold_per_vehicle`, party total is one vehicle, options with no transfer types price one unit on type 4.
- **Display rule:** cards show the per-person (or per-night / per-vehicle) price; the reply text states the total for the customer's party, quoted from the result.
- **Data-quality filters live in parsers:** ~25% of flights are wrong-destination and Air India INR fares below 12,000 are test data (both dropped); hotels have no `StarRating` (defaults to 0); 26 of 197 tours have no matching rate (dropped); packages with `totalPrice=0` are on request and sort after priced ones.
- Prices are live: re-running a search minutes later can move a fare or change the vehicle list. Compare like for like when verifying.

---

## 9. Web app (`web/`): stack and structure

Next.js 15.5, React 19.1, Tailwind v4 (`@tailwindcss/postcss`, no `tailwind.config`), lucide-react 0.460, react-markdown 10 + remark-gfm, Vitest 4, TypeScript 5.9. No state library, no DOM test environment.

- `next.config.ts`: `reactStrictMode`; `images.unoptimized` (plain `<img>`, unknown supplier hosts). Rewrites (afterFiles) proxy `/auth/*`, `/chat/sessions/*`, `/chat/messages/*`, `/health/*`, `/me/*`, `/tours/*`, `/itinerary/*` to `API_PROXY_TARGET` (default `http://127.0.0.1:8000`) when `NEXT_PUBLIC_API_URL` is empty (same-origin mode).
- `src/app/chat/stream/route.ts`: POST passthrough for SSE (rewrites buffer SSE; this route streams immediately). Node runtime, `force-dynamic`, forwards cookies, `duplex: "half"`, `X-Accel-Buffering: no`.
- Env: `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_MOCK_MODE` (`"true"` → in-browser fake backend `src/lib/mock.ts`; password `wrong` shows the auth error), `NEXT_PUBLIC_AUTH_VIDEO_URL` (phone auth video), `API_PROXY_TARGET` (server side).
- `public/brand/gujju-logo.svg` (client logo, self-hosted), `public/auth/poster.webp` (video poster), `public/brand/icon.svg` (fallback favicon; the tab icon is the company-data logo when there is one, §17.4).

### Routes (`src/app`)

- `layout.tsx`: fonts self-hosted via `next/font/local` from `src/app/fonts/` (variable woff2, Latin + Latin Extended + currency signs; never switch back to `next/font/google`: the Railway build fails whenever Google Fonts answers oddly) (Plus Jakarta Sans 400-700 `--font-sans-face`; Bricolage Grotesque 500-800 `--font-display-face`; both have the ₹ glyph), viewport (`maximumScale 1`, `viewportFit: cover`), `<html data-theme="dark">` plus the inline `THEME_BOOT_SCRIPT`.
- `page.tsx` → redirect to `/chat`.
- `login/page.tsx`, `signup/page.tsx` (first + last name, email, password ≥ 8, confirm; validates on blur/submit; 409 = email taken). Both skip to `/chat` when already signed in.
- `chat/page.tsx`: the whole app shell (sidebar, drawer, home hero, messages, composer, dialogs, detail panel).

### Components (`src/components`)

- `Sidebar.tsx`: 280 px, collapses to a 64 px rail; same component in the mobile drawer. Logo centred, services list, Search (Ctrl/Cmd+K), Saved cards, chats grouped Pinned/Today/Yesterday/Previous 7 days/Older with pin/rename/delete, Settings, Help, user + logout. Theme is not here; it lives in Settings.
- `Composer.tsx`: `hero` and `dock` variants; auto-grow; Enter sends, Shift+Enter newline; Ask/Plan radio (Ask = quick answers, Plan = full priced trip); service chip; send/stop button.
- `HomeHero.tsx`: empty-chat screen on the gradient with greeting, composer and quick-start chips.
- `MessageList.tsx`: bubbles; card groups; suggestion chips; `AssistantActions` (copy, regenerate, thumbs up/down saved to the server); edit last message; retry. Builds `optionFor` (see §10).
- `SegmentList.tsx`: streaming text plus ONE status line: the running step (`toolLabel`) or "Thinking", never both, no counts, gone once text arrives.
- `Markdown.tsx`: react-markdown over `plainSymbols(text)`; result tables → cards; prose tables → `.md-table-wrap` with `LabelledRow` adding `data-label` / `data-kind` per cell.
- `ResultTable.tsx`: `ResultComparison` and `OptionLookup = (name, hint?: {price?, nth?})`.
- `cards/Cards.tsx`: `RestaurantCard`, `TourCard`, `HotelCard`, `PackageCard`, `TransferCard`, `VisaCard`, `FlightRow`; `CARD_FOR`, `KIND_ICON`. `cards/parts.tsx`: `CardShell`, `HeartButton`, `RatingPill`, `PriceTag` (value, label, unit e.g. "/night", note e.g. stay total), `TagChips`, `BookButton`, `MetaLine`. `cards/CardCarousel.tsx`: carousel / list layouts, preloads first images, `CardsLoading` skeletons.
- `Carousel.tsx`: snap strip with arrows (from `sm`), hidden scrollbar.
- `detail/DetailPanel.tsx`: right slide-over (full width on phones, 480 px from `sm`), gallery with arrows, facts, bill-style price breakdown, "Ask the agent" + Book.
- `SettingsDialog.tsx`: tabs Profile, Travel (preferences), Appearance (dark/light/system), Chats (export .txt, clear all); bottom sheet on phones.
- `NameDialog.tsx` (one-time name prompt for older accounts), `SearchDialog.tsx`, `Select.tsx` (custom listbox; never use a native `<select>`), `TravelLoader.tsx`, `BrandingProvider.tsx` (`useBranding()`: the company, server-rendered first so no other logo flashes), `SafeImage.tsx` (fallback placeholder; rewrites tenant media to the CloudFront CDN), `BrandLogo.tsx`, `ItineraryPdf.tsx` (branded download card), `ItineraryView.tsx` (the Plan-mode day-by-day card with prices per step and the cost lines; logic in `lib/itinerary.ts`; the other cards fold under it).
- `auth/AuthShell.tsx` (sign-in/up frame), `auth/Field.tsx` (`Field`, `SubmitButton`, `FormError`, `AuthChecking`).

### Library (`src/lib`)

- `api.ts`: the only network boundary (`credentials: "include"`, `ApiError`, `isUnauthorized`, mock branch on every call). `sse.ts`: POST SSE parser.
- `types.ts`, `contract.ts` (TS mirror, used only by its test so far).
- `cards.ts` (`kindOf`, safe readers `str`/`num`/`strList`/`objList`/`obj`, `formatInr`, `imagesOf`, `titleOf`, `idOf`, `KIND_LABEL`), `cardRefs.ts` (`toCardRefs`, `KIND_TAG="__kind"`, drops identical flights), `cardActions.tsx` (context: open, isSaved, toggleSave, book), `optionMatch.ts` (name matching), `resultTable.ts` (hast table parser).
- `usePersisted.ts`: now only `takeLocalAccountData(userId)`, a one-time migration that uploads this account's saved cards and pins left in localStorage by older builds and deletes every account-data key. Account data lives on the server (§7).
- `segments.ts` + `useStreamSegments.ts` (streaming reducer, 1.2 s idle "Thinking"), `services.ts` (7 services, quick starts, `displayFirstName`), `sessionGroups.ts`, `plainSymbols.ts`, `theme.ts` + `themeBoot.ts`, `mock.ts`.

---

## 10. UI behaviour and design system

### A chat turn in the UI

1. Boot: `api.me()` (401 → `/login`), `listSessions`, restore the active session from localStorage. A travel loader shows meanwhile.
2. Open a chat: `listMessages`, then `/status`; if the server is still working, poll every 2.5 s with a "Still working" bubble.
3. Send: optimistic user bubble + pending draft; `api.stream` events feed `useStreamSegments`; `options` events attach card groups to the draft; `done` settles and adopts the server `message_id` and content.
4. `stop()` cancels on the server; `detach()` (switching chats, new chat) only stops listening and the server finishes the turn.
5. Cards: groups render as carousels (flights as a list). A markdown table whose rows name results becomes those cards instead of a table. `optionFor` matches row names to option items: exact normalised name, then a unique prefix, then a unique shortened name; when several items share a name the row's own price (±1 against `price_inr`, `price_per_adult_inr`, `per_night_inr`, `price_per_person_inr`, `total_inr`) and then its position pick the item. Groups already shown by a table are not drawn again below it. A table without a price column (packages) still becomes cards when at least half its rows match results.
6. Actions: regenerate (re-sends with `regenerate: true`), thumbs (optimistic, server-saved), edit (prefills composer), heart (saved cards stored on the account via `/me/saved-cards`, ≤ 50, optimistic with rollback), Book (sends a booking message), "Ask the agent" (prefills "About the {kind} {title}: "). Opening a card sets `?view={kind}&id={cardId}`; Back closes it.

### Look and feel

- **Tokens** (`src/app/globals.css`): `@theme` maps `--color-*` utilities to `--c-*` variables defined for `[data-theme=dark]` (default) and `[data-theme=light]`. Never nest `@theme` in a selector. Use tokens (`bg-bg`, `bg-surface`, `text-fg`, `text-fg-muted`, `border-border`) rather than raw colours.
- **Brand:** blue `#2b7fc8` (dark `#1f5f9e`), red `#e8503a`, black `#0b0b0f`, rating `#ffc107`, success `#1e9e5a`. The hero gradient runs black → blue → violet → magenta → red → sunset orange (`.hero-glow`; `.hero-glow-fixed` keeps it dark in the light theme).
- **Type:** Plus Jakarta Sans for text, Bricolage Grotesque for h1-h4 (`font-display`), tracking −0.02em on headings.
- **Notable classes:** `.chat-canvas`, `.md` (prose capped ~70ch), `.md-table-wrap` (prose tables; stacked labelled cards below 640 px), `.md-result-table`, `.travel-loader-icon`, `.select-pop`, `.press` (tactile scale), `.no-scrollbar`, `.skeleton`, `.card-in`, `.panel-in`, `.panel-pop`, `.status-in`, `.hero-rise`, `.hero-bloom`, `.word-rise`, `.glow-out`/`.chat-enter`/`.dock-enter` (home → chat handover).
- **Loader:** `TravelLoader` (plane, hotel, ticket, car glide in from left, bottom, right, top; blue, violet, magenta, orange; no frame; pure CSS; static plane under reduced motion). Use it for any page-level or status wait; keep the small spinner only inside buttons.
- **Auth screens:** desktop = black form side + gradient card "Plan a trip that lasts FOREVER" (no video on desktop; the client asked for that). Phones = client reel (gumlet mp4, cropped to its right side because its tagline is burned into the left half) fading behind the heading; the video element is only mounted on phones. The page never scrolls; only the form column does, with a hidden bar.
- **Responsive rules:** `lg` (1024 px) switches desktop sidebar ↔ drawer + slim mobile top bar (menu, logo, new chat). `sm` (640 px) switches result table ↔ cards, detail panel width, settings sheet ↔ dialog. `[@media(hover:none)]` reveals hover-only controls on touch. Safe-area insets pad the main column, mobile bar, composer, detail footer and settings. The main column keeps `min-w-0` so wide content cannot widen the layout. Verified at 360, 390, 768, 1024, 1280, 1440, 1920 px and landscape phones.
- **Motion:** one orchestrated entrance per screen; everything honours `prefers-reduced-motion` (global rule in `globals.css`).
- **Copy rules:** sentence case, plain verbs, no em dashes in UI copy, no emoji icons (lucide only), prices in en-IN format via `formatInr`.
- **Removed on purpose (do not re-add):** top bar on desktop, + and mic buttons in the composer, "Enter to send" hint, jump-to-latest button, theme toggle in the sidebar, result counts in the status line.

---

## 11. Testing

- `tests/conftest.py` puts the root on `sys.path` (run from root). Autouse fixtures: `_hermetic_fx` (sets `FX_DISABLE_LIVE_ROE=1`, clears the FX cache), `_clear_settings_caches`, `_clear_conversation_state`. Also `sample_currency_rates`, `fake_today` (2026-05-25); builders in `tests/factories.py`.
- `FX_DISABLE_LIVE_ROE` gates `fx.live_rate_to_inr` / `live_rate_map` only. `fx._roe_pair` / `convert_supplier_price` (called from `parsers.py` and `tour_pricing.py`) still try the network unless a test mocks them; this is why the full suite is slow.
- HTTP mocking: `test_integration.py` uses `responses`; other tests monkeypatch.
- Key files: `test_contracts.py`, `test_ui_payload.py`, `test_chat_modes.py`, `test_tool_name_repair.py`, `test_malformed_tool_call_recovery.py`, `test_thread_repair.py`, `test_tour_fixes.py`, `test_restaurant_fixes.py`, `test_flight_fixes.py`, `test_fx.py`, `test_currency_and_detail.py`, `test_option_price_basis.py`, `test_injection_guard.py`, `test_prompt_tool_names.py`, `test_prompt_tool_args.py`, `test_voice*.py`.
- Web: Vitest under `web/src/lib/*.test.ts` (segments, resultTable, cards, cardRefs, optionMatch, plainSymbols, sessionGroups, contract). Pure functions only; put testable logic in `src/lib`.
- **Before calling a UI change done:** `npm run typecheck`, `npm test`, then check it in a browser at a phone width and a desktop width (Playwright screenshots are fine). For backend changes run the relevant pytest files.

---

## 12. Environment variables (names only; values live in `.env` / Railway)

- **Required to boot:** an LLM key for `LLM_PROVIDER` (`OPENROUTER_API_KEY` for the default `openrouter`, or `ANTHROPIC_API_KEY`). Real searches need `BOOKING_TOKEN`. Chat API also needs `DATABASE_URL` (or `DATABASE_PUBLIC_URL`; `sslmode=require` is added for non-local hosts) and `SESSION_SECRET` (generate per environment).
- **LLM:** `LLM_PROVIDER`, `ANTHROPIC_MODEL`, `OPENROUTER_MODEL`, `OPENROUTER_BASE_URL`, `OPENROUTER_PROVIDERS` (default `Google,DeepInfra,Cloudflare,Novita`, sent as provider order with fallbacks; dropping it has caused blank replies), `SELFHOSTED_*`, `SYSTEM_PROMPT_VERSION`.
- **Booking:** `BOOKING_BASE_URL`, `BOOKING_B2C_BASE_URL` (must be `https://www.gujjutours.com`; `stagingb2c` 404s), `BOOKING_TOKEN` (must carry all service types), `BOOKING_TRANSFER_TOKEN` (transfer inventory; the main token returns empty there), `BOOKING_HOTEL_STATIC_TOKEN` (optional hotels-only account), `BOOKING_FLIGHT_TARGET`, `BOOKING_TENANT_ID`, `FLIGHT_LIST_TENANT_ID`, `FLIGHT_SEARCH_TENANT_ID`, `FLIGHT_LIST_CUSTOM_HOST`, `BOOKING_ROE_VERIFICATION_TOKEN`. The supplier JWT expires 2027-05-25.
- **FX / pricing:** `AED_TO_INR`, `USD_TO_INR`, `EUR_TO_INR`, `GBP_TO_INR`, `SGD_TO_INR` (fallbacks only), `ROE_BASE_CURRENCY`, `FX_DISABLE_LIVE_ROE`, `PAYMENT_BUFFER_DAYS`, `DEPOSIT_PCT_*`, `TCS_*`, `EMI_TENURES`.
- **HTTP / misc:** `HTTP_TIMEOUT_SECS`, `HTTP_MAX_RETRIES`, `PLACE_RADIUS_KM`, `RESTAURANT_DETAIL_WORKERS`, `RESTAURANT_DETAIL_FANOUT`, `WHATSAPP_DB_PATH`, `ITINERARY_DIR`, `PUBLIC_BASE_URL`, `NO_COLOR`.
- **Chat API:** `CORS_ORIGINS`, `COOKIE_SECURE`, `ADMIN_EMAILS` (admin panel; unset = nobody is an admin).
- **White label (chat API):** `COMPANY_DATA_URL` (required to turn white label on; no URL is written in the code; unset or `off` = built-in GujjuTours branding, logged as `branding_off`), `COMPANY_DATA_TOKEN` (optional; default `BOOKING_TOKEN`), `BRANDING_REFRESH_HOURS` (default 24, minimum 1).
- **Cities:** `CITY_SUPPLIER_LOOKUP` (`0` turns the supplier city fallback off; the tests set it).
- **Telemetry (off unless an endpoint is set):** `OTEL_EXPORTER_OTLP_ENDPOINT` (or `..._TRACES_ENDPOINT`), `OTEL_EXPORTER_OTLP_HEADERS`, `OTEL_SERVICE_NAME`, `OTEL_CAPTURE_CONTENT` (default false), `OTEL_SDK_DISABLED`, `OTEL_PYTHON_DISABLED_INSTRUMENTATIONS` (e.g. `psycopg`). See `docs/OBSERVABILITY.md`.
- **WhatsApp:** `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM`.
- **Voice:** `VAPI_*`, `VOICE_CALL_PROVIDER`, `VOICE_SERVICE_URL`, `LIVEKIT_*`, `TWILIO_TERMINATION_*`, `SARVAM_API_KEY` (or `SARWAM_AI_API_KEY`), `SARVAM_STT_MODEL`, `SARVAM_SPEAKER`, `SARVAM_TTS_SAMPLE_RATE`.
- **Web:** `API_PROXY_TARGET`, `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_MOCK_MODE`, `NEXT_PUBLIC_AUTH_VIDEO_URL`.

Never print, log, commit or paste secret values (`.env`, `railway-env*.txt`). Refer to them by name.

---

## 13. Branches and workflow

| Branch | Role |
|---|---|
| `main` | v2 baseline. Not the deploy source for the chat stack. |
| `fix/*`, `feat/*` | One change per branch, cut from the current release line, tested locally. |
| `release/2026.11.17` | Current release line (all countries, admin panel, OpenTelemetry on top of 2026.10). Finished fix/feat branches merge here with `--no-ff` (`merge: <branch> into release/2026.11.17`) after tests pass. Plan: `docs/PLAN-global-admin-otel.md`. `release/2026.10` is the previous line (plan `docs/RELEASE-2026.10-PLAN.md`). |
| `chat/nextjs/development` | **Deployment branch** for the Next.js web service AND the chat API service on Railway. A push deploys both immediately. |
| `chat/development` | Deployment branch for the Streamlit service. |
| `voice/development`, `whatsapp/development` | Deployment branches for voice and WhatsApp. |
| `*/saftey/development` | Safety copies of the deployment branches. |

Rules for agents:

1. Work on a `fix/*` or `feat/*` branch. Commit and push to it freely.
2. Merge into `release/2026.11.17` when the change is tested.
3. **Never merge or push to a deployment branch (`chat/nextjs/development`, `chat/development`, `voice/development`, `whatsapp/development`) unless the user explicitly says so in the current conversation.** A push there goes live. When the user does ask, remind them to check Railway env vars first (e.g. the current `BOOKING_TOKEN` on chat-api).
4. Never force-push shared branches; never rewrite release history.
5. Commit messages: conventional prefixes (`fix(web):`, `feat(tours):`, `merge:`), a short body explaining why.
6. **Docs land with the code, never after.** Before any commit, update every doc the change touches: this file (facts, tool params, gotchas), the client release notes (`docs/Release-Notes-2026.10.docx`) and the module's client verification report (`docs/*-Verification-Report.docx`) when client-visible behaviour changed. A commit whose docs are stale is not ready.

---

## 14. Deployment (Railway, Nixpacks; no Dockerfile or Procfile)

- Root `nixpacks.toml`: python312 + gcc, `/opt/venv`, `pip install -r requirements.txt`.
- `railway.toml` (chat API): `PYTHONPATH=/app uvicorn api.main:app --host 0.0.0.0 --port $PORT`, healthcheck `/health`, timeout 120 s, restart on failure ×3. Service watches `chat/nextjs/development`, root `/`.
- `web/railway.toml` + `web/nixpacks.toml` (Node 22, `npm ci`, build, `npm run start`): web service, same branch, **root `/web`**. Both files are needed so Railway does not pick up the root Python config.
- `railway.streamlit.toml` (`streamlit run surfaces/streamlit_app.py`, health `/_stcore/health`), `railway.voice.toml` (`uvicorn voice_service:app`), `railway.whatsapp.toml` (`uvicorn surfaces.whatsapp_app:app`), `railway.livekit.toml` (`pip install -r requirements.livekit.txt && python voice_livekit.py start`, 1 replica).
- Postgres is a Railway database; migrations run on chat-API boot (logged, not raised).
- Web service env: `API_PROXY_TARGET` (internal URL of chat-api) or `NEXT_PUBLIC_API_URL` (cross-origin; then set `CORS_ORIGINS` and `COOKIE_SECURE`).
- Full procedure, rollback and service map: `docs/DEPLOY-railway.md`.

---

## 15. Deeper docs

- `docs/architecture.md`: layering, adding tools and surfaces.
- `docs/agent_flow.md`: agent loop, tool inventory, API state.
- `docs/API-AND-TOOLS-REFERENCE.md`: the 27 verified supplier endpoints.
- `docs/LOCAL-TESTING.md`: local chat stack setup and checks.
- `docs/DEPLOY-railway.md`: Railway services, branch mapping, rollback.
- `docs/RELEASE-2026.10-PLAN.md`: degradation ladder and behaviour rules.
- `docs/PLAN-nextjs-ui-and-db.md`, `docs/adr-001-time-aware-itinerary.md`, `docs/FIXES-v3.md`, `docs/ISSUES-and-CLIENT-RESPONSE.md`, `docs/voice_*`, `docs/call_steps.md`.
- Client verification reports (`docs/*-Verification-Report.docx`, `docs/*-qa/`), including `docs/Website-Comparison-Fix-Verification-Report.docx` (cheaper hotels, apartments, refundable hotels, adventure tours). New client reports are DOCX only.
- Client release notes: `docs/Release-Notes-2026.10.docx` (every module in the release; update it with each client-visible change).

---

## 16. Known gaps and gotchas

- Only hotel IDs 206 and 509 are confirmed real; search `CLIENT_PLACEHOLDER` for values awaiting the client.
- Transfers in reference data use placeholder Place IDs; live search works by hotel name.
- Tour timeslots exist in the supplier API (Burj Khalifa has 33) but no agent tool exposes them to the customer yet.
- Hotel descriptions need one call per hotel; only 8 of 21 Dubai hotels have CDN photos (`parsers.hotel_image_urls`).
- Three B2C tour endpoints are dead upstream; see `docs/API-AND-TOOLS-REFERENCE.md`.
- `/chat/stream` detached turns live in one process; scaling the API to several replicas needs a shared store first.
- Restaurant data has no availability; only ~9 Dubai restaurants, all vegetarian.
- Flight results can contain the same flight from two suppliers; the UI shows one card per airline + flight numbers + times + fare.
- Tour photos: `GET /tours/{id}/images` → B2C `/api/tours/medias` (search gives one photo). Global Village came back from autocomplete as an unsellable Klook listing; `get_tour_options` swaps an all-unpriced tour for the website's priced listing of the same name.
- `plan_itinerary_tool`: no visa when the customer said so (`rules.customer_excluded`); flight times are dropped unless a flight is in the package or the customer stated them; the plan is cached for the PDF AFTER pricing, and the PDF takes its prices and total from that plan. The last day of a trip is a travel day (never an "empty day"); activities without slots start at their time of day (dinner/night 19:30, Global Village 16:00, safari/sunset 15:00).
- Plan mode full days (`scheduling.py`, `mcp_tools/plan_pricing.py`): arrival = airport pickup, hotel, 120 min rest, then up to 2 activities; full days aim at 540 min of activities with breakfast at the hotel, lunch and dinner placed in the gaps; departure = check-out, at most one activity, drop-off leaving 4 h before the flight. Dinner is "included" when a tour serves it (`serves_dinner`), else a restaurant within 6 km of the last place that is open then (`meal_venue`, places from `reference_data/dubai_attractions.json`), else the hotel. Airport legs are priced from the per-vehicle airport tours by the hotel's zone (smallest vehicle that seats the party). Tours are priced once per option chosen (`tour_price`, cached); the catalogue search runs with `search_tours(enrich=False)` to skip the timeslot fan-out. `usable_slots` reads both `start` and `time` keys.
- `agent._customer_words` reads only the customer's part of each message: the Plan mode [system] block says "no flights, visa or meals they did not ask for", and read as customer words it removed the visa from every plan.
- Re-planning (Plan mode changes): `plan_itinerary_tool` takes a tour's start times from the supplier (`_tour_slots`), never from the caller (the model sent each tour's last planned time as its only slot and pinned Dubai Frame into a full day); a tour whose own date is full moves to another day instead of being dropped; the day fill offers the last plan's tours first (stable days) and skips one this turn's message names and the caller left out (`rules.customer_named_now`, from `set_conversation_text(..., latest=)`); fillers need a published duration. A visa price must be one `get_visa_info` quoted in the chat (`quote_registry.was_quoted`), else the live fare is looked up (the model sent Rs 3,500; the fare is Rs 7,752.29). The visa line is named by `quote_registry.label_for`. A hotel's standard check-in later than the arrival does not push the rest. Tours the plan could not place come back in `excluded` and show on the card as notes. `_ensure_visa_party_total` stays out of turns that built a plan.
- Plan cache across restarts: `_LAST_PLANS` is in memory, so the chat API seeds it from the latest saved itinerary card (`api.main._seed_plan_from_history` → `agent_tools.seed_plan`) before each turn. When the PDF is for the same trip as the plan, the plan's days and lines are used, not the model's.
- Visa timing: a question like "will the visa be ready for my 22 Oct flight" answered without a `get_visa_info` call this turn is re-asked (`agent._recheck_visa_timing`, both paths) so the lookup runs for that date and `_enforce_visa_timeline` can add the timeline; the model had answered a 4-days-away flight with "plenty of time" from an older lookup.
- Hotel by name: `_resolve_hotel_by_name` prefers the autocomplete hit whose name equals the query ("Pullman Dubai Creek City Centre" had resolved to "... Residences", a different property).
- Search first: on the first step of a turn whose customer message names a service and a date (`agent._search_tools_asked`), the model is bound with only the matching search tools and `tool_choice="required"` (`_search_first_model`, a LangGraph dynamic model). Unforced, gemma-4-26b answered "tours in Bangkok on 12 Dec" with invented prices; the unsourced-price guard re-asked (+~7 s) and the fake table showed first. Offered every tool, it opened with display_options_tool or list_packages. Turns went from 37-48 s to 14-25 s.
- Supplier retries: a 5xx is retried after 0.5 s x attempt (was 2 s then 4 s, as for timeouts); `optionRate` gets one retry (`BookingApiClient.request(retries=...)`). An option the supplier cannot price returns 500 every time and held the whole tour search up 7 s.
- City spellings: the supplier's city search does not fold accents ("Zurich" finds no city, "Zürich" does). `reference_data/city_spellings.json` maps a plain name to the supplier's spelling (Zürich, Malé for Male/Maldives, São Paulo, Bogotá, Málaga, Düsseldorf, Medellín, Kraków, Xi'an for Xian); `supplier_city` asks in that spelling and matches rows accent-free. Add a city only after checking the plain name finds no city row. `scripts/build_airports.py` applies `PREFERRED` even when the airport is filed under another town (KUL under Sepang; Kuala Lumpur had resolved to Subang SZB).
- `agent_tools` has a module `logger` (the `except` branches that logged used to raise NameError).
- Web: `formatInr` shows paisa as two digits (₹5,606.20, never ₹5,606.2); whole amounts stay without decimals. Hotel cards show the property type next to the stars.
- "Build a package" form (`web/src/components/PackageBuilder.tsx`, logic in `lib/packageBuilder.ts`) on the Packages home screen sends one plain request in Plan mode; Plan mode plans only the parts listed.
- Cabin is normalised (`normalize_cabin`): the supplier returns zero fares, silently, for any cabin that is not a bare code.
- Tour city ids are not hotel city ids. The supplier files tours under their own city ids: Osaka is 4918 for hotels (0 tours) and 164147 for tours (291, as gujjutours.com lists); Jaipur 1117 (1 tour) against 236352 (29). `search_tours` therefore calls `resolve_city(..., service="tours")`, which asks the tours autocomplete before the hotels one (curated Dubai keeps 244520). Anything else that searches a city's TOUR catalogue must pass `service="tours"` too.
- A country after a comma picks the city in that country: "London, Canada", "Perth, UK", "Cambridge, New Zealand". Rows are filtered by country (aliases UK/USA/UAE/Turkey/Scotland... in `_COUNTRY_ALIASES`), and a second autocomplete pass asks "London Canada" because the plain name's first page holds only the best-known London. Without a country the supplier's first city of that name wins. The tool docstrings tell the model to add the country when the name exists in several countries.
- Website coverage check (17 Nov 2026): gujjutours.com's sitemaps list 1,830 tour/package cities in 86 countries. With the two rules above, 1,777 of the 1,790 with a readable name resolve to the website's exact city id (1,641 before). The 13 left are small towns the supplier's autocomplete does not list as cities at all (Kalba, Chur, Side, Komodo, Hana and some Japanese and Vietnamese towns); the website reaches them only through tour pages.
- A real city with no priced tours on the date answers `nothing_in_city` with the date (it used to ask the model to paste an empty table). A transfer to a hotel the supplier lists only as a point of interest (Marina Bay Sands) uses that point; a named hotel that cannot be found says so instead of "you called transfers without a hotel". A flight segment with no carrier name shows its airline code.
- Answer information questions without dates (client ask, 23 Nov 2026). Distance / "how long to get there" goes to `get_distance`. `search_hotels` with a `hotel_name` and no dates returns `hotel_facts` (static info + description: "Does Atlantis have a pool?" is answered "2 outdoor swimming pools"); `check_in`/`check_out` are optional in its schema for that reason. `search_tours` with no customer date runs for tomorrow (IST) and returns "from" prices per adult like the website's tour pages (`price_basis_note: from_price_per_adult`, party totals removed); `travel_date` and `adults` are optional in its schema. Exact party prices (`get_tour_options`) and bookings still ask for the date. Restaurants never needed a date; supplier and website both list only vegetarian Dubai restaurants (website sitemap still names Rasoi Ghar and Bol Gappa, the supplier says "No record found" for both and the website's list does not show them).
- City names tolerate typos ("Ahemdabad"): `resolve_city` falls back to a close match for names of 6+ letters, and `rules.customer_said` accepts the corrected spelling. Without both, a misspelt origin could never be searched.
- A reply with no tool call this turn may only quote ₹ amounts that some tool (or the customer) produced in the thread; a repeated request answered from memory ("I have already pulled those") is re-searched (`agent._research_unsourced`).
- Tour search gives one photo per tour and no supplier API we hold returns the gallery; `booking_api.endpoints.call_tour_page` reads `tourImages` from the website's tour page (resolves by id, any slug) when a card is opened.
- Flight options carry `airline_logos` (CDN `/uploads` + the segment's `airlinelogoPath`, UI-only). While streaming, a half-written markdown table is held back and shown as the loader (`web/src/lib/pendingTable.ts`).
- The website adds a hotel markup that varies by hotel (4.0% to 11.4% seen; 8-27%, median ~11.7%, across all of Dubai on 6-10 Nov 2026); the chatbot quotes the supplier rate until the client confirms the rule. The website's own search is public: `POST www.gujjutours.com/api/x-hotels/search-stream` (NDJSON, needs the city `locationId` from `/api/x-hotels/hotel-lookup`), price = `StartPrice` (AED) x sellingROE; its star buttons default to 3-5 and its Refundable filter judges the cheapest rate only. The website's visa cards (3-4 working days, Express 1 working day) disagree with its own visa article (2–4 days, 24–48 hours); the chatbot follows the article.

---

## 17. All countries, admin panel, OpenTelemetry (Nov 2026)
Built on `feat/global-admin-otel` (plan: `docs/PLAN-global-admin-otel.md`). Where these notes and an earlier section disagree, these notes are newer. QA screenshots: `docs/all-countries-qa/`, `docs/admin-qa/`, `docs/otel-qa/`.

### 17.1 All countries

Facts this change adds or changes, for the lead to merge into AGENTS.md.

#### §1 What this is
- No longer "focused on Dubai": the supplier sells worldwide and every tool now takes any city it knows. Dubai keeps its curated data (areas, attractions, airport zones, hotel list).

#### §3 Layout
- `reference_data_loader.py` also reads `reference_data/airports.json` and, for a city not in `cities.json`, asks the supplier (lazy import of `booking_api.endpoints.call_entity_search`, the same pattern as `geo.py`).
- `reference_data/airports.json`: generated by `python -m scripts.build_airports` (OurAirports, public domain; large + medium airports with scheduled service and an IATA code; ~3,250 airports, ~440 KB, short keys `n,c,cc,lat,lng,s`). Main airport per city: a `PREFERRED` choice for multi-airport cities (London LHR, Paris CDG, Bangkok BKK, Dubai DXB...), then large before medium; `ALIASES` add names like Bali -> DPS, Maldives -> MLE. Do not edit by hand; re-run the script.
- New `mcp_tools/city_support.py`: `unknown_city(city, service)`, `nothing_in_city(city, service)`, `require_city(...)`. One wording for every tool; both keep `error_type: "UnsupportedRoute"`.

#### §4 Tools
- `reference_data_loader.resolve_city(name, *, supplier=True, service=None)`: cities.json first (exact, IATA of a curated city, close spelling >= 6 letters); then `supplier_city(name)`: autocomplete rows of type city (hotels service, then tours) whose name IS the query (or a close spelling), returning the same dict shape plus `source: "supplier"` and `iata` (by name from airports.json, else the nearest large airport within 120 km / medium within 60 km). A curated city without a supplier id (the Indian origins) gets the supplier's `city_id`/`country_id` merged in (India is country 245 at the supplier, not cities.json's 105). Cached per process (hits and confirmed misses; a failed call is not cached). `supplier=False` is offline: use it whenever arbitrary words are scanned (`search_flights._origin_from_conversation` does).
- `CITY_SUPPLIER_LOOKUP=0` turns the supplier fallback off (also the visa country table); `tests/conftest.py::_offline_city_lookup` sets it for every test. Tests that need the supplier path set it to 1 and mock `booking_api.endpoints.call_entity_search` / `booking_api.call_visa_countries` (see `tests/test_all_countries.py`).
- Verified ids (Nov 2026): London 17745/215, Bangkok 245585/133, Singapore 70926/115, Paris 7359/181, Bali 314293/153 (tours list only), Mumbai 271805/245. Hotel and tour autocomplete share one city id space.
- `resolve_iata(name)`: cities.json, a raw 3-letter code found in airports.json (LGW, DMK), the city's main airport in airports.json, then the supplier city's airport. The 13 Indian origins keep their codes. The supplier has no airport lookup (`call_entity_search` services flights/airports/cities return nothing; hotels rows of type airport exist but are not used).
- Tours / packages / restaurants / hotels: the "Dubai only, offer the Dubai equivalent" refusals are gone. An unknown name says "We could not find a city called X"; a real city the supplier sells nothing in says "The supplier has no <service> in X". `list_packages` no longer crashes on `int(None)` for a row whose city has no supplier id (it prices under the searched city).
- Restaurants: `restaurant_catalog.resolve_destination` tries cities.json, then a Dubai place ("Dubai Marina"), then the supplier city. The supplier's "No record found for the given criteria" (Singapore) is an empty city, answered with `nothing_in_city`, not `RestaurantSearchFailed`. Restaurants still exist only in Dubai.
- Hotels: `_resolve_hotel_by_name(name, city_id, city_name="")` uses the resolved city's name (no Dubai/Abu Dhabi/Sharjah loop, no "dubai" curated fallback). `area=` outside Dubai matches the area against the hotel's address text (`_address_names_area`); Dubai keeps `dubai_areas.json`. The transfer `next_step` carries `destination_city`.
- Transfers: tool renamed `search_airport_transfer_dubai` -> `search_airport_transfer` (module `search_transfers.py`), new arg `destination_city` (default "Dubai", second positional after `arrival_date`). Dubai uses `cities.json` `default_dubai_airport` (DXB with its Google place id) exactly as before; any other city uses its main airport from airports.json with an empty place id and the name `"<airport name>(<iata>)"`. Hotel queries are `"<hotel> <city>"` and prefer rows in the city. Live 17 Nov 2026: Singapore (Changi) and Bangkok (Suvarnabhumi) return 20 vehicles each. `agent._RENAMED_TOOLS` maps the old name so saved chats still work; `agent._TOOL_NAMES_RE` accepts both.
- Visa: `get_visa_info` resolves the destination through the supplier's own visa table (`resolve_visa_country`, `visa_countries()` cached 6 h; failure not cached): country name, 2-letter code, aliases (UAE, UK, USA...), or a city through its country (Dubai -> 213). Supplier visa ids differ from cities.json (Singapore 115, not 191). Table on 17 Nov 2026: Australia 2, Egypt 109, France 181, Oman 87, Singapore 115, Thailand 133 (Visa on Arrival), UAE 213, UK 215, Vietnam 219. A country not in it: "We do not sell visas for X" plus the list; table unreadable: `VisaInfoFailed` "could not check", never a "no". Offline fallback still resolves the UAE. Result carries `country`.
- `visa_timeline(..., country="UAE", country_code="")`: wording "(<country> weekends excluded)" and "Approval is decided by <country> immigration"; default weekend Fri-Sat for EG, OM, SA, QA, KW, BH, JO, else Sat-Sun (the supplier's own weekend list still wins).
- `get_destination_tips_tool`: a city without curated tips returns `curated: False` and a neutral message, not an error.

#### §5 / prompts
- v3 persona is "a senior trip planner" (title "Trip Planner (Gujju Tours)"), sells "worldwide"; wave 2 is `search_airport_transfer` (city + best hotel). Prompt estimate 2,994 of the 3,000 cap: no room left, trim before adding. Voice persona "Senior Trip Planner". v1/v2 prompts only had the tool renamed.

#### §7 Chat API
- Itinerary card payload (`options` kind `itinerary`) carries `destination`; `_seed_plan_from_history` passes it back to `seed_plan`.
- Follow-up chips no longer name Dubai ("Find hotels there", "Find flights there", "Only vegetarian places").
- PDF download name follows the trip: `itinerary_store.save_itinerary_pdf` writes `<id>.name` next to the PDF (`download_name(destination)` -> "Singapore-itinerary.pdf"); `/itinerary/{id}.pdf` (chat API and WhatsApp) and Streamlit use `get_itinerary_filename(id)`. App titles say "GujjuTours Trip Planner".

#### §8 Pricing
- Unchanged: supplier money is AED-based for every destination (it is the account, not the city); same ROE rules.

#### §10 Web
- `lib/itinerary.ts`: `Itinerary.destination` (from the card, "" on older cards); `visaNote(note)` names the country from the agent note ("The Singapore visa is needed; ..."). `ItineraryView` title "Your <destination> itinerary" or "Your itinerary".
- `lib/services.ts` quick starts and starters cover Dubai, Singapore, London, Bangkok, Bali, Thailand visa. `packageBuilder.defaultPackageForm().city` is "" (the form asks for a destination, placeholder "e.g. Dubai, Singapore, Bangkok"). `layout.tsx` description and signup subtitle no longer say Dubai.
- `components/Markdown.tsx` `PRICE` accepts ₹/INR/AED/USD/EUR/GBP/SGD/THB/MYR/IDR/JPY/AUD/OMR/QAR/SAR and $ € £ ¥ ฿. The old pattern contained literal backspace bytes (0x08) where `\b` was meant, so "INR 500" was never a price cell.

#### §16 Gotchas
- `plan_itinerary_tool(destination_city=...)` now drives everything: `_tour_facts_index`, `_catalogue`, `_tour_slots_cached`, `_display_name`, `_tour_id_for`, `_fill_candidate`, `_mark_dinner_tours`, `_exact_tour_totals`, `_hotel_record`, `_airport_legs`, `_annotate_meals` all take `city` (default "Dubai"); the visa is the destination's (`get_visa_info(destination_country=<city>)`, line "<Country> tourist visa", `visa_note` names the country); the output and the remembered plan carry `destination`; `generate_itinerary_pdf_tool(destination="")` falls back to the plan's city.
- `mcp_tools/plan_pricing.py`: `place_of`, `meal_venue`, `_restaurants`, `airport_transfer` take `city`. Attractions and areas are Dubai-only; elsewhere meals are placed from the hotel's position (a supplier restaurant within 6 km if any, else the hotel). Airport legs outside Dubai use the city's "Airport Pickup/Dropoff" per-vehicle tours when their options name no zone.
- `scheduling.build_itinerary(destination=...)`: "Arrive in <destination>".
- `tour_pricing.tour_image_url(tour_id, date, tour_name="")`: Dubai's catalogue first, then the tour's own city found via autocomplete by name.
- Supplier gaps by country (17 Nov 2026): restaurants only in Dubai; visas only for the 9 countries above (Indian passport only); hotel availability was down for our account everywhere (NOCOUNT_ERROR) so non-Dubai hotel pricing is unverified, but catalogues are there (London 5,585, Bangkok 2,631, Singapore 483 properties). Packages: Singapore lists 25.
- Plan guards added after the Singapore QA run (hotel availability down): `search_hotels` remembers every quoted stay price (`quote_registry.remember("hotel", ...)`); `plan_itinerary_tool` ignores a `hotel_total_inr` no hotel search quoted (it re-searches, and says why in `hotel_note`); the model had billed "Marina Bay Sands Rs 1,50,000". A placeholder `hotel_name` ("Unavailable", "TBD", "hotel"...) is no hotel (`_NO_HOTEL_NAMES`). Auto-filled tours are capped at 4x the city catalogue's median per-adult price (`_filler_price_cap`; a Rs 1,17,758 fishing charter had filled a day).
- QA screenshots: `docs/all-countries-qa/` (Singapore and Bangkok tours, Mumbai-London flights, UAE visa, Singapore plan at 1440 and 390 px, Dubai tours).
- Known model gap (not this change; same with the old prompt in an A/B of 4 runs each): gemma-4-26b answers a first "Show me tours in X" turn with an invented table and no tool call; a regenerate searches. Worth a guard like `_research_unsourced` for result tables without prices.

### 17.2 Admin panel

Facts to fold into AGENTS.md when `feat/global-admin-otel` merges. AGENTS.md itself was
not edited on this branch (parallel branches touch it).

#### §3 Repository layout

- `api/` gains `admin.py` (router `/admin-api`, `require_admin`), `admin_repository.py`
  (admin SQL + `add_search_rows`), `search_log.py` (pure: tool calls -> search_log rows).
- `migrations/` now runs 001..009.

#### §7 Chat API

Endpoints (all GET, read-only, `require_admin`: signed-in AND email in `ADMIN_EMAILS`,
else **404** `{"detail":"Not Found"}`, also when signed out; bad UUIDs 404 too):

| Path | Purpose |
|---|---|
| `/admin-api/overview?days=30` (1-365) | KPIs (total/new/active users, chats, turns, searches, failed, thumbs up/down), `daily` series (active_users, signups, turns, searches, failed_searches; days in Asia/Kolkata), `searches_by_tool`, `top_destinations` (top 10, case-insensitive), `recent_failed` (10) |
| `/admin-api/users?q=&page=&page_size=` (≤100) | accounts with last active (last customer message), chats, messages, searches; sorted by last active |
| `/admin-api/users/{id}` | profile, `facts` (user_memory), saved cards count, searches, `last_active`, sessions (title, pinned, created, updated, messages, searches) |
| `/admin-api/sessions/{id}/messages` | full transcript: messages with `options` (cards), `feedback`, `tool_calls` (input + `output_preview` cut to 2,000 chars, `output_chars`); writes one `admin_audit` row (`view_transcript`, session id) per read |
| `/admin-api/searches?tool=&user_id=&q=&errors_only=&from=&to=&page=&page_size=` (≤200) | search_log rows newest first with the customer email; `q` matches destination, origin, email, error, args text; `from`/`to` are IST calendar days; also returns `tools` (distinct tool names) |

- `/auth/me` returns `user.is_admin` (bool). Login/register responses do not.
- `search_log` rows are written in `_turn_events` right after the assistant reply is saved,
  from the same `tool_calls` list (`search_rows()` → `admin_repository.add_search_rows`),
  inside try/except: a failure logs `search_log_write_failed` and never fails the turn.
- Admin endpoints are the one deliberate exception to "every query has user_id in WHERE";
  they read across accounts and are reachable only through `require_admin`.

Migration `009_search_log` (idempotent):

- `search_log`: id, user_id (CASCADE), session_id (CASCADE: deleting a chat deletes its
  searches), message_id (SET NULL: a regenerated reply keeps its searches), call_index,
  tool, args JSONB (args > 8,000 chars stored as `{"_truncated": true}`), origin,
  destination, start_date, party, result_count, error, latency_ms (always NULL for now),
  created_at. Indexes: (created_at), (user_id, created_at), (tool), UNIQUE
  (message_id, call_index) so a reply is never logged twice.
- `admin_audit`: admin_email, action, target, created_at.
- Backfill on every boot for assistant replies that have no search_log rows yet
  (`NOT EXISTS` + `ON CONFLICT DO NOTHING`). Helper SQL functions `search_log_try_jsonb`,
  `search_log_int`, `search_log_party` mirror `api/search_log.py`: keep both in step.
- Derivation rules: destination = destination_city | destination_country | destination |
  city (NOT hotel_name: transfers name a hotel); origin = origin_city | origin; start date =
  check_in | travel_date | departure_date | arrival_date | search_date | start_date | date;
  party = "2 adults, 1 child, 1 infant, 1 room" from adults (or sum of `rooms[].adults`),
  children (or `len(child_ages)`), infants, rooms (int or list length); result_count =
  len(options) | total_results | len(results) | len(items); error = output `message` when
  `error` is truthy (else the error string, else "failed"), or plain-text output starting
  with "Error".
- Every tool call is logged, including helpers (plan, lookup, exchange rate); the UI groups
  tools into services (`lib/admin.ts serviceOfTool`).

Data table addition: "What each customer searched | `search_log`"; "Admin transcript reads |
`admin_audit`".

#### §9/§10 Web

- `next.config.ts` rewrites also proxy `/admin-api/:path*`.
- Routes: `src/app/admin/layout.tsx` (guard: `api.me()`, not `is_admin` → `/chat`,
  401 → `/login`; desktop 240 px sidebar, phones a sticky top bar with tabs; the page
  itself scrolls), `admin/page.tsx` (Overview: 8 KPI tiles with sparklines, columns per
  day for active users, messages, searches with failed inside, bars per service and top
  destinations, recent failures), `admin/users/page.tsx` (search + table, cards below
  `md`), `admin/users/[id]/page.tsx`, `admin/chats/[id]/page.tsx` (read-only transcript),
  `admin/searches/page.tsx` (filters in the URL: text, tool via custom `Select`, from/to,
  "Failed only"; table below `md` becomes cards; 50 per page).
- `components/admin/AdminUi.tsx`: `PageHeader`, `Panel`, `KpiTile`, `Sparkline` (SVG),
  `ColumnChart` and `BarList` (CSS), `Pager`, `StatusPill`, `Loading` (TravelLoader),
  `ErrorNote`, `Empty`. No chart library. `.admin-bar` / `.admin-bar-x` grow-in animations
  in globals.css (cut by the reduced-motion rule).
- `MessageList` takes `readOnly` (no edit, retry, regenerate, rating buttons or
  suggestion chips; shows "Customer rated this reply good/bad") and `extraFor(m)`
  (the admin transcript puts each reply's time and tool calls there).
- `CardActions.readOnly`: `HeartButton` and `BookButton` render nothing.
- `Sidebar` shows an "Admin" item (ShieldCheck) above Settings only when `user.is_admin`.
- `User.is_admin?: boolean` in `lib/types.ts`. `lib/admin.ts` holds the admin response
  types and pure helpers (tested in `admin.test.ts`). `api.ts`: `adminOverview`,
  `adminUsers`, `adminUser`, `adminTranscript`, `adminSearches`; mock mode stubs in
  `mock.ts` build them from the browser's mock chats, and the mock user is an admin.

#### §11 Testing

- `tests/test_search_log.py` (pure extraction).
- `tests/test_admin_api.py`: access rule without a DB; with a LOCAL Postgres in
  `DATABASE_URL` (127.0.0.1/localhost) it also runs migrations twice, checks the backfill
  equals `search_rows()` and adds no duplicates, and calls every endpoint as admin,
  customer and signed out (skipped when no local DB). It creates and deletes its own users.
- Web: `src/lib/admin.test.ts`.
- QA screenshots: `docs/admin-qa/` (1440 px and 390 px).

#### §12 Environment

- Chat API: `ADMIN_EMAILS` (comma separated, case-insensitive; read per request; empty
  or unset = nobody is an admin). Set it on the chat-api Railway service before deploying.

#### Gaps

- `latency_ms` is not filled (the agent's tool_calls carry no timing); the OpenTelemetry
  branch can supply it.
- The live write path was not exercised by a real agent turn locally (the local
  OpenRouter key returned 401); it is covered by `add_search_rows` tests and the same
  extraction the backfill test checks.
- The backfill re-checks replies without rows on every boot; cheap at today's volume.

### 17.3 OpenTelemetry

Local stack: `docker compose -f observability/docker-compose.yml up -d` (Grafana LGTM on http://localhost:3005, OTLP on 4317/4318) and `python observability/load_dashboard.py` (dashboard `observability/grafana-dashboard.json`). See `docs/OBSERVABILITY.md`.

Facts to merge into AGENTS.md when this branch lands (the lead edits AGENTS.md).

#### §3 Repository layout

- Add: `observability.py   OpenTelemetry setup + helpers (spans, metrics, log bridge); off unless OTEL_EXPORTER_OTLP_ENDPOINT is set`.
- Architecture boundaries: `observability.py` imports only the standard library and
  OpenTelemetry (LangChain's callback base lazily). `booking_api/`, `mcp_tools/`,
  `llm.py`, `agent*.py` and `api/` may import it; it imports none of them.

#### §7 Chat API

- `api/main.py` calls `observability.init_telemetry("gujjutours-chat-api")` and
  `observability.instrument_fastapi(app)` at module level (the middleware and the
  psycopg hook must exist before the first request / connection), and
  `observability.bridge_logging()` in `lifespan` right after `configure_logging`
  (attaching earlier would make `logging.basicConfig` a no-op and silence the console).
- A turn is wrapped in `observability.turn_span(...)` inside `_stream_turn.run()`;
  `_produce` runs via `observability.bind_context(_produce)` so the worker thread
  joins the turn's trace; `annotate_turn(tools=..., reply=...)` after the turn;
  `turn_failed(e)` in `_produce`'s except.
- `/health` and `/health/db` are excluded from server spans. ASGI `send`/`receive`
  spans are off (an SSE turn sends hundreds of chunks).
- Incoming `traceparent` is honoured, so a turn from the web is one trace.

#### §4 Tools / §6 ui_payload

- `ui_payload.wrap_tool` runs each tool through `observability.traced_tool(name, ...)`:
  span `agent.tool <name>` with `agent.tool.result_count`, `agent.tool.outcome`
  (ok / error / exception), metrics `agent.tool.calls`, `agent.tool.duration`.

#### booking_api

- `BookingApiClient.request` is now a wrapper around `_request(..., call=...)` inside
  `observability.supplier_span(method, path, host)`: one span per supplier call
  (retries included) with `supplier.endpoint`, `http.response.status_code`,
  `supplier.error_code` (from the body, e.g. `NOCOUNT_ERROR`: hotel availability answers
  HTTP 200 with `error.code` NOCOUNT_ERROR when a chunk has no rooms), `supplier.body_status`,
  `supplier.attempts`. Metric `supplier.errors{endpoint,code}`. Headers are never recorded.
  Tests that monkeypatch `BookingApiClient.request` still work.

#### llm.py

- Every chat model gets `callbacks=observability.llm_callbacks("<provider>")`
  (None while off): span `llm.chat <model>` with `gen_ai.*` model, finish reason and
  token usage (OpenRouter returns usage on the streamed final chunk), errors with
  `http.response.status_code` (401 when the key is revoked), metrics `llm.calls`,
  `llm.duration`, `llm.tokens`, `llm.errors`. Streamed chunks concatenate strings, so
  `_unrepeat` turns "stopstop" back into "stop".

#### Threading

- Supplier fan-outs use `ThreadPoolExecutor` in many tools; the
  `opentelemetry-instrumentation-threading` package (enabled with the rest) carries the
  OTel context into pool threads so those spans stay under their tool. It carries only
  the OpenTelemetry context, not the `rules` ContextVars.

#### §11 Testing

- `tests/test_observability.py` (12 tests): disabled = no-op in a fresh interpreter;
  enabled with in-memory span/metric/log exporters (`init_telemetry(span_exporter=...,
  metric_reader=..., log_exporter=..., instrument_libraries=False)`); supplier span has
  endpoint/status/NOCOUNT_ERROR and no Authorization; tool, turn and LLM spans; content
  not captured by default. The global tracer provider can be set once per process, so
  the enabled tests share one module fixture.
- Web: `web/src/lib/telemetry.test.ts`.

#### §12 Environment variables

- Add **Telemetry (chat-api and web):** `OTEL_EXPORTER_OTLP_ENDPOINT` (unset = off),
  `OTEL_EXPORTER_OTLP_HEADERS` (secret; Python needs URL-encoded values, `%20` for a
  space), `OTEL_SERVICE_NAME`, `OTEL_CAPTURE_CONTENT` (chat-api; default off),
  `OTEL_TRACES_SAMPLER` / `_ARG`, `OTEL_METRIC_EXPORT_INTERVAL`, `OTEL_LOGS_LEVEL`,
  `OTEL_PYTHON_DISABLED_INSTRUMENTATIONS`, `OTEL_SDK_DISABLED`. Setup per backend:
  `docs/OBSERVABILITY.md`.

#### §9 Web

- `web/src/instrumentation.ts` (in `src/`, because the app uses the `src/` layout; Next
  ignores a root `instrumentation.ts` then): registers `@vercel/otel` only when
  `NEXT_RUNTIME === "nodejs"` and an OTLP endpoint is set; service `gujjutours-web`;
  fetch propagates `traceparent` only to the `API_PROXY_TARGET` origin.
  `src/app/chat/stream/route.ts` also injects `traceparent` explicitly
  (`propagation.inject`, a no-op without a registered SDK).
- Deps (exact): `@vercel/otel` 2.1.3, `@opentelemetry/api` 1.9.1, `api-logs` 0.223.0,
  `sdk-logs` 0.223.0, `instrumentation` 0.223.0, `resources` 2.12.0, `sdk-metrics` 2.12.0,
  `sdk-trace-base` 2.12.0 (npm warns it is deprecated in favour of `sdk-trace`; it is
  the peer `@vercel/otel` 2.1.3 asks for).
- Gotcha seen while testing: `next.config.ts` rewrites are resolved at BUILD time, so
  `API_PROXY_TARGET` for the JSON endpoints must be set when running `npm run build`
  (the SSE route reads it at runtime). On Windows `npm start` fails because the script
  uses `${PORT:-3000}`; run `npx next start -p <port>` locally.

#### §16 Gotchas

- Python deps (exact, in requirements.txt): `opentelemetry-api/sdk/exporter-otlp-proto-http`
  1.39.1, `opentelemetry-instrumentation(-fastapi/-requests/-httpx/-psycopg/-threading)` 0.60b1.
  1.39.1 was already in the venv (pulled in by other packages); keep SDK and
  instrumentation versions in step (1.39.x ↔ 0.60bx).
- With psycopg instrumented, each turn has ~40 `INSERT` spans from the LangGraph
  Postgres checkpointer; drop them with `OTEL_PYTHON_DISABLED_INSTRUMENTATIONS=psycopg`
  if they cost too much at the backend.
- The OTLP log handler's `flush` starts a thread; at interpreter exit that raises, so
  `bridge_logging` uses a subclass that swallows the RuntimeError.

### 17.4 White label (company-data API)

Each of the client's customers (35+ travel companies) gets its own deployment. Deploying for a new company = setting that company's supplier token; nothing is set in the admin panel.

- The client's `GET /api/member/v1/company-data` (Bearer = the agent's token) answers `result.website` (used as the company name), `logo`, `mobile`, `email` for whichever agent the token belongs to. GT-021's token issued 30 Nov 2026 returns GujjuTours' profile; its older token (exp May 2027) returned all nulls, GT-018 gets 403.
- `branding.py`: `fetch_company_data(url, token)` (https only, private/loopback hosts refused, logo downloaded: SVG/PNG/JPG/WebP by header or content sniff, max 1 MB; empty profile, 401/403 and non-JSON raise `BrandingError`), `current()` / `set_current()`, `DEFAULT` (= GujjuTours, what the app showed before), `Branding.is_default_brand` (name normalises to "gujjutours"), `company_data_url()`, `company_data_token()`, `refresh_hours()`.
- `api/branding_routes.py`: at boot (`lifespan`) `load_saved()` applies the last saved row at once, then `refresh_loop()` checks the API in the background now and every `BRANDING_REFRESH_HOURS`. `refresh()` saves a success (`repository.save_branding`, `changed_at` moves only on a change) or the error (`record_branding_error`; last good details stay). A change runs `on_change`: `api.main` drops the cached agent (keeps the Postgres checkpointer) so the next turn's prompt has the new name and contact.
- Public `GET /branding` (`company_name`, `phone`, `email`, `has_logo`, `logo_version`, `is_default`) and `GET /branding/logo?v=<hash>` (bytes from the DB copy, cached 1 day, CSP `sandbox` so an SVG opened directly cannot run script). Proxied by `next.config.ts` (`/branding`, `/branding/:path*`).
- Where the brand shows: web logo (`BrandLogo`; blank placeholder until known; falls back to the company name if the image fails), collapsed-rail initial, page title (`generateMetadata` in `layout.tsx` via `lib/brandingServer.ts`, read per request), chat export names, Help (company email, then phone; GujjuTours keeps its contact page); agent prompt (`agent._brand_lines`: "You work for X" and the only phone/email it may give; nothing added while the brand is the default); `rules.get_handoff_contact()` and `rules.injection_reply()`; PDF (`itinerary_pdf`: GujjuTours keeps its banner letterhead, any other company gets a drawn header with its logo and contact plus a footer line).
- PDF: any company the API answered for (GujjuTours included) gets the drawn header with the API logo and contact; the designed banner images are only the fallback while nothing has come from the API. The web favicon is the API logo (`generateMetadata` `icons`), fallback `public/brand/icon.svg`.
- WhatsApp, voice (Vapi `voice_service.py`, bridge `surfaces/voice_app.py`, LiveKit `voice_livekit.py`) and Streamlit have no `branding` table: they call `branding.start_auto_refresh()` (in-memory, same checks, a daemon thread every `BRANDING_REFRESH_HOURS`) and `branding.on_change(...)` drops their cached agent. Greetings use `branding.spoken_name()` ("Gujju Tours" for GujjuTours). Set the same `BOOKING_TOKEN` (and optional branding variables) on those services.
- Not from the API: the auth-screen video (`NEXT_PUBLIC_AUTH_VIDEO_URL`). Hard-coded "Dubai" in the off-topic reply is unchanged.
- Tests: `tests/test_branding.py` (fetch rules, refresh/keep-last-good, prompt, rules, PDF, public endpoints), `web/src/lib/branding.test.ts`. `tests/conftest.py` sets `COMPANY_DATA_URL=off`. QA screenshots: `docs/branding-qa/`.
- Windows gotcha: run `npm test` from a path with an upper-case drive letter (`C:\...`); from `c:/...` Vitest loads two copies of itself and every suite fails with "Cannot read properties of undefined (reading 'config')".
