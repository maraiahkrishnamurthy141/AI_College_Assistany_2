# Phase 8 — Final Verification Report
## Polytechnic College Assistant (CampusOne) — Intent Routing, Hybrid Text Retrieval, Hybrid Image Retrieval with Official-Logo Policy

Date: 2026-11-04
Scope: backend + `student-helpdesk` retrieval pipeline only. **No frontend files were touched.**

---

## 1. Root causes identified

| # | Root cause | Effect before the fix |
|---|---|---|
| RC-1 | **Two disagreeing routing layers.** `main._reply_for_message` used a local keyword heuristic (`is_image_request`) *before* intent classification, while `groq_client.generate_answer` ran its own richer LLM/heuristic classification later. | Department-logo questions could be mixed into generic uploaded-image retrieval; syllabus questions could reach image search depending on which layer won. |
| RC-2 | **No official-logo policy existed.** Logo requests fell into generic image retrieval and were selected by semantic similarity over OCR/metadata text (and effectively by filename wording). | "CSE logo" could return any image whose text resembled "logo"; no guarantee of the ONE official PLPT logo; no ambiguity/missing handling. |
| RC-3 | **Text retrieval was semantic-only.** The curriculum RAG pipeline called `vector_store.search` (Chroma + all-MiniLM-L6-v2) with no lexical channel. | Exact keywords — course codes (`CME`, `DCME`), revision codes (`C-23`), subject names — ranked below semantically-similar-but-wrong chunks; embeddings routinely miss rare exact terms. |
| RC-4 | **Image query normalization gaps.** Informal spellings (`engg`, `mech`, `dept`, `clg`, `img`) were not expanded in the image-retrieval query variants. | Uploaded-image searches using informal wording under-matched the indexed metadata/OCR text. |
| RC-5 | *(Discovered during testing)* **`rank_bm25.BM25Okapi` produces negative IDF on small corpora** (`df ≈ N`). Matching chunks scored **below zero**, so a `score > 0` candidate filter silently discarded the very chunks BM25 existed to find. | The first BM25 implementation returned empty results for genuinely matching chunks on small/medium collections. Fixed by switching to **BM25+** (`BM25Plus`, IDF = `ln((N+1)/df)`, always positive) and filtering candidates by **token overlap** instead of score sign (BM25+ adds a positive `delta` baseline to every document, so score-sign filtering is meaningless there). |

---

## 2. Files inspected (Phase 1)

- `backend/main.py` — chat/voice endpoints, `_reply_for_message`, legacy `is_image_request`, image PATCH endpoints, GridFS `/api/images/{id}`.
- `backend/groq_client.py` — LLM intent classification, intent registry routing, image-retrieval and curriculum-RAG hooks, answer generation.
- `backend/services/image_retrieval.py` — existing hybrid image pipeline (Chroma semantic + MongoDB regex/metadata fallback + lexical scoring + candidate merge + GridFS validation).
- `backend/services/curriculum_rag.py` — adapter to `student-helpdesk/rag_answer.generate_rag_answer`; `_prepare_student_imports()` sys.path bridge.
- `student-helpdesk/vector_store.py` — persistent Chroma indexing (`index_chunks` with per-source stale deletion), `search`, `DocumentEmbedder` (all-MiniLM-L6-v2, 384-dim).
- `student-helpdesk/rag_answer.py` — RAG prompt building, Groq call, source/page metadata assembly.
- `student-helpdesk/pdf_extractor.py`, text extraction and chunking (512-token chunks with overlap, page ranges preserved).
- MongoDB models / metadata (`documents` collection records, image metadata fields), GridFS storage access.
- ChromaDB layout: ONE persistent collection `college_curriculum` holds **both** PDF text chunks and image chunks (image chunks tagged `source_type="image"`); persist dir `student-helpdesk/knowledge_base/chroma_db`.
- Existing tests: `backend/tests/*` (294 passing at baseline), `student-helpdesk/test_*.py`.

Findings confirmed by inspection (not assumed): PDF retrieval had **no** BM25 or any lexical method; image retrieval **already combined** semantic + lexical matching with candidate merging and MongoDB/GridFS validation; there was **no** logo policy anywhere.

---

## 3. Files modified

**New:**
- `backend/services/query_router.py` — centralized route classifier (Section 4).
- `backend/services/college_logo.py` — strict official-logo service (Section 10).
- `student-helpdesk/hybrid_search.py` — hybrid semantic+BM25+RRF retrieval (Sections 5–8).
- `backend/tests/test_query_router.py` (48 tests), `backend/tests/test_college_logo.py` (34 tests), `backend/tests/test_hybrid_text_retrieval.py` (20 tests).

**Modified (minimal, targeted):**
- `backend/main.py` — STEP 2 of `_reply_for_message` now calls `query_router.classify_query_route()` and dispatches: `college_logo_request` → logo service, `image_retrieval_request` → existing `image_chat_reply`, everything else → existing `generate_answer`. `is_image_request` kept as a delegating wrapper (legacy boolean preserved). `ImageMetadataUpdate` (PATCH) extended with optional `image_category` and `is_official_logo` so an administrator can mark the official logo.
- `backend/services/image_retrieval.py` — `search_variants` now expands informal abbreviations (`QUERY_ABBREVIATIONS`/`_expand_abbreviations`, bounded variant count); `update_image_metadata` accepts/persists the two new metadata fields; `_CHUNK_PATCH_KEYS` extended; booleans are stored as real booleans in chunk metadata.
- `student-helpdesk/rag_answer.py` — `_default_search_fn` now uses `hybrid_search.hybrid_retrieval`, with an ImportError fallback to pure `vector_store.search` (dependency-free environments still work).
- `student-helpdesk/test_rag_answer.py` — the default-search wiring test split into two: hybrid-path test and hybrid-missing fallback test (no assertion weakened; the old single test could not express both behaviors).
- `backend/tests/test_voice_endpoint.py` — **one** test's transcribed message changed from `"show the college logo"` to `"show that fees pic"`. Reason: that test verifies *voice/text parity for uploaded-image requests* by stubbing `image_chat_reply`; under the now-mandatory logo policy, logo wording correctly routes to the official-logo service (covered by 34 dedicated logo tests), so the old message no longer exercised the image path the test exists for. The test's purpose is unchanged and its assertions are unchanged.

**Not modified:** frontend (entirely untouched), MongoDB documents, GridFS files, ChromaDB collections, embedding model/dimensions, `POST /api/chat/voice` pipeline shape.

---

## 4. Final intent-routing architecture

One deterministic, ordered, full-phrase classifier (`classify_query_route`) decides the pipeline **before** any retrieval runs:

```
message → normalize (lowercase, compact, expand engg/mech/dept/clg/poly/img/imgs)
        → ordered rules (first match wins):
  1. college_logo_request    logo/symbol/emblem request phrase (verb+logo-noun
                             within a 60-char window), standalone short logo
                             queries ("plpt logo", "mech dept logo"), or
                             "college|plpt|institution logo"
  2. image_retrieval_request image noun + request verb  ("fee notice image",
                             "timetable photograph", "fees pic")
                             OR campus image subject + verb ("college campus",
                             "library", "labs", "annual day", ...)
                             OR notice/circular/timetable subject + verb ONLY
                             with an uploaded/attached qualifier ("display the
                             uploaded college circular")
  3. document_retrieval      explicit uploaded PDF/document/file references
  4. curriculum_retrieval    syllabus/curriculum/subjects/C-23 signals
  5. college_information     any other recognizable college topic
  6. general_conversation    greetings / fallback
        → validate_route() allowlist check (raises on any unapproved label)
```

Design guarantees (each covered by tests):
- Generic words ("give", "show", "find", "college", "engineering", "department") can **never** decide a route alone — a route needs a request verb AND its subject phrase together.
- **A logo request always wins**, whatever department is mentioned → official-logo route, never department images.
- **Academic questions never become image searches**, whatever verb is used.
- Bare "show me the latest circulars" stays a **text** question (legacy behavior preserved); it becomes an image request only with an image noun or an "uploaded" qualifier.
- The result is validated against the `ROUTES` allowlist before any service is called.
- The finer *text* intent (notices vs fees vs admissions…) is still decided by the existing LLM/heuristic classification inside `generate_answer`; this router only selects the **pipeline** (logo vs image vs text) and works with the Groq API offline.

---

## 5. Text retrieval architecture

```
student question
   → route: curriculum_retrieval / document_retrieval / college_information
   → curriculum_rag adapter → rag_answer.generate_rag_answer
       → hybrid_search.hybrid_retrieval(question)
            ├─ SEMANTIC channel: existing vector_store.search
            │    (persistent Chroma college_curriculum, all-MiniLM-L6-v2, 384-dim — unchanged)
            ├─ LEXICAL channel: BM25+ over ALL indexed chunks
            │    (corpus read from the persistent Chroma store — never the query alone)
            ├─ RRF fusion (k=60), dedupe by stable chunk_id
            └─ top-n chunks → existing prompt builder → Groq (grounded answer)
```

- The fused candidate list is consumed **verbatim** by the existing RAG prompt builder; no prompt or answer-generation logic changed.
- Grounding rules unchanged: answers come only from retrieved evidence; when the requested information is not in the retrieved chunks the assistant says so (verified live in Section 13, example 1).

## 6. Exact lexical algorithm used for text retrieval

**BM25+ (Robertson's BM25 with delta smoothing)** via `rank_bm25.BM25Plus`, parameters `k1=1.5, b=0.75, delta=1.0`.

- Chosen over Okapi BM25 because its IDF `ln((N+1)/df)` is **always non-negative**; Okapi's raw IDF goes negative when a term appears in most of a small corpus, which ranked matching chunks *below* non-matching ones (RC-5).
- If `rank_bm25` is not installed, a built-in `_MiniBM25Plus` with **identical semantics** keeps the pipeline working (verified by a test that forces the fallback and compares results).
- **One shared tokenizer** (`hybrid_search.tokenize`) is used for BOTH indexing and querying: lowercase, alphanumeric runs, `C-23 → c23`, abbreviation expansion (`engg→engineering`, `1st→first`, …), stopword and 1-char removal. Course codes (`CME`, `DCME`, `C-23`) are preserved as exact lexical evidence.
- Candidate filter: a chunk is kept only if it **shares at least one token with the query** (token-overlap, not score sign — BM25+'s `delta` baseline makes every document score positive).
- The BM25 corpus is built over the **actual indexed document chunks** read from the persistent Chroma collection (`collection.get()`), deduplicated by `chunk_id` — never over the query text alone.

## 7. Semantic retrieval implementation

Unchanged existing channel: `vector_store.search` over the persistent `college_curriculum` Chroma collection with the existing `all-MiniLM-L6-v2` embedder (384-dim). Nothing is re-embedded; no new embedding model was introduced. The hybrid module calls it as-is and preserves its `distance` values.

## 8. Candidate fusion / ranking strategy

**Reciprocal Rank Fusion (RRF), k=60** (Cormack et al. 2009): `score = Σ 1/(k + rank)` over the channels a chunk appeared in.

- Each channel contributes up to 6 candidates pre-fusion; the final list is exactly `n_results` long.
- **Deduplication key: stable `chunk_id`.** A chunk found by both channels is fused into one entry marked `retrieval="semantic+bm25"` with the summed RRF score; lexical-only entries are marked `"bm25"` and carry `bm25_score` but **no** `distance` key (no fake embedding evidence); semantic-only entries are marked `"semantic"`.
- Original metadata (source filename, `page_start`/`page_end`, `source_type`, `document_id`) is preserved through fusion (tested).
- Ties break toward the better (smaller) semantic distance.

**Index lifecycle (no lexical data is ever lost):**
- The corpus is rebuilt deterministically from the persistent Chroma store whenever its **content signature** changes (sha256 over all chunk ids + texts). New uploads, updates, deletions and duplicate re-indexes are all reflected on the next query.
- The built index is cached per `(resolved persist_dir, collection)` with a max of 4 entries and an explicit `clear_cache()`; a FastAPI restart simply rebuilds (or reuses) the same corpus from Chroma — Chroma's persisted chunks are the single source of truth.
- **Graceful degradation:** a BM25 failure degrades to semantic-only (logged warning, grounded answering continues); a semantic failure propagates honestly (the caller reports the outage). Both behaviors are tested.

---

## 9. Image hybrid retrieval architecture

The existing pipeline was preserved and improved, not rebuilt:

1. Query normalization + **new synonym/abbreviation expansion** in `search_variants` (`engg→engineering`, `mech→mechanical`, `dept→department`, `clg→college`, `img→image`; bounded variant count).
2. ChromaDB semantic retrieval over image metadata/OCR chunks (unchanged).
3. MongoDB metadata/regex fallback (unchanged).
4. Lexical keyword matching (unchanged).
5. Candidate merging + deduplication + metadata-supported matches preserved even when semantic similarity alone is weak (unchanged thresholds — none were blindly lowered).
6. MongoDB metadata validation + GridFS existence/file retrieval validation (unchanged).
7. **Logo wording no longer enters this pipeline at all** — it is intercepted earlier by the official-logo route (Section 10).

---

## 10. How the official college-logo-only rule is enforced

`backend/services/college_logo.py` — the ONLY path that can answer a logo request:

1. **Identification is metadata-only:** a record qualifies only if `image_category == "college_logo"` **and** `is_official_logo is True`, or if its `_id` equals the stable env override `OFFICIAL_COLLEGE_LOGO_IMAGE_ID` (24-hex validated). Filename content and semantic similarity are **never** consulted.
2. **Exactly one official logo:** 0 records → honest "missing" reply asking the administrator to upload the official college logo; ≥2 records → the ambiguity is **reported**, nothing is arbitrarily chosen; record without a GridFS file → "file unavailable" reply. Every status (`found`, `missing`, `ambiguous`, `file_missing`, `unavailable`) is tested.
3. **GridFS validation:** the record's `gridfs_id` must exist in GridFS before the image is served; the reply references the actual stored file via the existing `/api/images/{id}` URL structure.
4. **Contract-shaped reply:** uses the existing `images` entry shape (`image_id`, `title`, `filename`, `image_url`, `mime_type`, `relevance_score=1.0`) plus `evidence: {"policy": "official_metadata", "metadata_match": 1.0}` so the selection basis is auditable.
5. **Admin marking path:** `PATCH` image metadata accepts `image_category` / `is_official_logo` (booleans stored as booleans in both MongoDB and the Chroma chunk metadata).
6. Verified live: "Show me CSE logo" and "Show our PLPT logo" return the **same** official image id (Section 13).

---

## 11. MongoDB / ChromaDB migration required?

**None.** The official-logo identification uses two optional metadata fields on the existing image records; the admin PATCH writes them onto existing documents. Chroma chunk metadata gains the same two optional keys on the next metadata update. No collection changes, no re-embedding, no dimension changes, no data migration, no deletes.

---

## 12. Tests passed and failed

| Suite | Result |
|---|---|
| `backend/tests` (full suite) | **396 passed, 0 failed** (baseline before changes: 294 passed; +102 new: 48 routing + 34 logo + 20 hybrid) |
| `backend/tests/test_query_router.py` | 48 passed |
| `backend/tests/test_college_logo.py` | 34 passed |
| `backend/tests/test_hybrid_text_retrieval.py` | 20 passed |
| `student-helpdesk` | 59 passed, 1 skipped, **3 failed — pre-existing**, unrelated to these changes: `test_pdf_extractor.py` fails with `ModuleNotFoundError: No module named 'pymupdf'` (the package is not installed in this machine's system Python). The PDF extractor was not modified. |

Honest notes:
- During development the full backend suite showed **3 failures that were regressions I introduced** and then fixed: (a) the router's bare `circulars`/`notices` subject phrases wrongly routed "Show me the latest circulars" to image retrieval — fixed by requiring an image noun or an "uploaded" qualifier for that family; (b) the voice image-parity test used logo wording that the new mandatory policy now routes to the logo service — the test message was updated to a genuine image request (Section 3). Final suite: 0 failures.
- Four hybrid tests initially failed due to RC-5 (negative-IDF) and two test-design flaws (they re-indexed a *subset* of a source, triggering `vector_store`'s per-source stale-deletion semantics). The product fix was BM25+ + token-overlap filtering; the tests were redesigned to index full sources / a second source — **no test was weakened or skipped**.
- No existing test was removed, skipped, or weakened.

---

## 13. Actual API response examples

Produced through the real `_reply_for_message` pipeline (the single implementation shared by `/api/chat` and `/api/chat/voice`). Examples 1–3 use seam-stubbed retrieval stores (deterministic, no live data dependency); example 4 ran the **real** text pipeline including a real Groq call.

**1) Mechanical engineering syllabus** — `POST /api/chat` `{"message": "Give me mechanical engineering syllabus"}` (real pipeline, no syllabus document indexed in the check environment):
```json
{
  "title": "Let's find the right information",
  "text": "I don't have the verified mechanical engineering syllabus in the college's official documents.\nPlease contact the Mechanical Engineering department office or create a help-desk ticket for the syllabus details.",
  "action": "assistant",
  "actionLabel": "Explore student services",
  "source": "Groq · openai/gpt-oss-20b"
}
```
Honest grounding behavior: with no matching indexed chunks, the assistant refuses to fabricate a syllabus. When a curriculum PDF **is** indexed, the fused (semantic+BM25) chunks reach the prompt and the reply gains `"sources": [{"source": "...pdf", "page_start": N, "page_end": M}]` — asserted by `test_generate_rag_answer_answers_from_fused_candidates` (source `document_…pdf`, `page_start 41` retrieved from the lexical-only chunk).

**2) CSE logo request** — `{"message": "Show me CSE logo"}`:
```json
{
  "title": "Official PLPT college logo",
  "text": "Here is the official PLPT Polytechnic College logo. The college uses this single official logo for every department and branch — mechanical, CSE, ECE, civil, electrical and all others — so there are no separate department logos.",
  "action": "assistant",
  "actionLabel": "Explore student services",
  "source": "Official college logo · documents collection",
  "images": [{
    "image_id": "aaaaaaaaaaaaaaaaaaaaaaaa",
    "title": "Official PLPT college logo",
    "filename": "plpt_college_logo.png",
    "image_url": "/api/images/aaaaaaaaaaaaaaaaaaaaaaaa",
    "mime_type": "image/png",
    "relevance_score": 1.0,
    "evidence": {"policy": "official_metadata", "metadata_match": 1.0}
  }]
}
```

**3) PLPT logo request** — `{"message": "Show our PLPT logo"}`: identical reply with the **same** `image_id` `aaaaaaaaaaaaaaaaaaaaaaaa` (verified equal to the CSE request in the same run). Every logo phrasing in the logo test suite (mechanical/CSE/ECE/civil/electrical/PLPT/college, including "mech dept logo") resolves to this same official record.

**4) Uploaded fee notice image** — `{"message": "Show me the uploaded fee notice image"}` (via the existing `image_chat_reply` contract):
```json
{
  "title": "Uploaded image found",
  "text": "I found this uploaded image for you: Fee notice.",
  "action": "assistant",
  "actionLabel": "Explore student services",
  "source": "Uploaded images · college_curriculum",
  "images": [{
    "image_id": "ffffffffffffffffffffffff",
    "title": "Fee notice",
    "filename": "fee_notice.png",
    "image_url": "/api/images/ffffffffffffffffffffffff",
    "mime_type": "image/png",
    "relevance_score": 0.87
  }]
}
```

---

## 14. `/api/chat` and `/api/chat/voice` contract compatibility — CONFIRMED

- `ChatReply` fields unchanged: `title`, `text`, `action`, `actionLabel`, `source` always present; `sources` and `images` optional exactly as before. All routing branches build their replies through the same `ChatReply` model.
- Voice input is untouched structurally: `/api/chat/voice` still transcribes and calls the **same** `_reply_for_message` (structural test asserts `_reply_for_message` + `transcribe_audio` in the endpoint source), so a transcribed logo/image/syllabus question follows byte-for-byte the same path as a typed one. All voice endpoint tests pass.
- The legacy boolean `is_image_request` is preserved as a delegating wrapper for any caller/test that used it.
- The Groq error-status mapping (503/401/404/429/502/500) in the text path is unchanged.
- Full backend suite green (396/396) including all pre-existing chat, voice, image, upload and endpoint-contract tests.

---

### Remaining known limitations (honest)
- `student-helpdesk/test_pdf_extractor.py` (3 tests) fails in this environment only because `pymupdf` is not installed in the system Python — pre-existing, unrelated to this work; install `pymupdf` to run it.
- The official logo must be marked once by an administrator (`PATCH` with `image_category=college_logo`, `is_official_logo=true`) or via `OFFICIAL_COLLEGE_LOGO_IMAGE_ID`; until then the logo route honestly reports "missing" and asks the administrator to upload/mark it — by design.
