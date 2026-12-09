# Decision model client: our own small HTTP adapter, not langchain-typesafe

**Decision (2026-11-25, spike #4):** Jev (`typesafe/jev-1.14`) is called through our own small HTTP adapter against OpenRouter's Decisions API (`POST https://openrouter.ai/api/alpha/decisions`). We don't use [`langchain-typesafe`](https://pypi.org/project/langchain-typesafe/). It is maintained (0.1.0, 11 Nov 2026) and handles choices and images, but it is built for TypeSafe's own API and key.

**Measured** (28 letter cutouts, 512 px images, one call per sketch, 9 scored calls per client; [details](../spikes/2026-11-jev-client/README.md)):

| | Plain HTTP adapter | langchain-typesafe (shimmed to OpenRouter) |
|---|---|---|
| Digital sketch, 5 cutouts | 5/5 in 3 of 3 calls | 5/5 in 3 of 3 calls |
| Paper photo, 23 cutouts | 23/23 in 5 of 6, 22/23 in 1 | 23/23 in 5 of 6, 21/23 in 1 |
| Median time (digital / paper) | 0.24 s / 0.41 s | 0.23 s / 0.45 s |
| 160 px image, wrong key, unknown model, timeout | HTTP error, no cost | typed errors, no cost |

Both clients perform the same. Jev itself varies from run to run, so the count check from [models.md](models.md) stays.

**Why**
- **OpenRouter needs a shim.** The package always adds `/v1/systemone` to `base_url`, so the spike had to override a private property. If the shim is wrong, our key goes to api.typesafe.ai.
- **The cost is lost.** The parsed answer drops OpenRouter's `usage.cost`, and we report every cent.
- **Nothing to gain.** Answers, speed and image handling are the same. Its extras (typed errors, checked questions, a swappable transport) are a few lines to copy.

This holds whether or not #3 adopts LangChain. The reasons are the endpoint and the cost, not the extra dependency.

**Consequences for the Jev client (#43) and record/replay (#41)**
- Use `httpx2` with a transport passed in. Define the questions as Pydantic models and check them before sending. Pad images to 512×512 and check the size before sending (160 px was rejected).
- Use typed errors (bad request, wrong key, rate limit, timeout, server error). The response body goes in a field, never in the message. Read `usage.cost` from every response.
- **The recorder must drop the response's `id`.** It is OpenRouter's account-linked generation id.
- **Re-keying the fixtures:** #41 keys replays on a hash of the whole request body ([models](models.md)), not on `Prompt.content_hash`, which only covers the template. For Jev the body holds the questions and the images, so each image counts without a separate hash. The spike's fixtures predate that key: #43 re-records them or rebuilds each request from the 28 cutout PNGs kept beside them.

Look again if we move to TypeSafe's own API, or if the package learns OpenRouter's URL and keeps the cost.

**Fixtures:** [`backend/tests/fixtures/jev/`](../../backend/tests/fixtures/jev/) holds `digital-sketch.letters.json`, `paper-sketch.letters.json` and `cutouts/*.png`. Each JSON file has the request with image hashes and the raw response with its cost. There are no headers, keys or generation ids.

**Spend:** 19 billed Jev calls, $0.011849 ([breakdown](../spikes/2026-11-jev-client/README.md)). 8 error-case requests returned no usage and are counted as $0.

## The client (#43)

Code: `backend/app/llm/decision.py`; `DecisionClient(settings, ledger=...)` with `decide(state, questions)` and `adecide(...)`. Model `DECISION_MODEL` (`typesafe/jev-1.14`), key `OPENROUTER_API_KEY`. `httpx2` is now a runtime dependency.

- **Questions:** `YesNo` (answer: probability of yes), `Choice` (label, probability per label, confidence), `Scale` (expected level, probability per level, confidence). Pydantic models, checked before sending. One call can carry many questions; the state is text and `Picture`s.
- **Images:** `Picture.from_bytes` fits the image inside 512x512, pads with its corner colour and re-encodes as PNG (so photo metadata is gone). `Picture(...)` always does this, so a JPEG, a small image or a PNG with metadata goes out as a fresh 512x512 PNG; a colour key (`tRNS`) counts as transparent in any mode.
- **Fail closed:** every question id gets an answer or `AskUser(reason)`. `AskUser` comes from a refusal (a `refusal` or `error` field on the answer, or HTTP 403, which OpenRouter uses for moderation), a missing answer, an answer of the wrong kind, a label that is not an option, a probability outside 0..1, a body that is not JSON, and Jev being down (timeout, 408, no connection, 429, 5xx; all questions then). Our own mistakes raise instead: a bad request (other 4xx), a bad key or no credit (401, 402) and a spent run budget. That is our reading of "fail closed": a visible error beats every sketch asking the user. Errors carry the response body in `.body`, never in the message.
- **Refusal shape is assumed:** no refusal has been seen from Jev yet, so the `refusal` and `error` fields and the 403 mapping are guesses covered by hand-written answers. Anything that does not match the expected answer shape asks the user anyway.
- **State and names:** only text and `Picture` are accepted in the state (a hand-made image part would skip the 512 px check). Question ids and option labels cannot be `id`, `user`, `request_id`, `generation_id`, `response_id` or `session_id`, which recordings drop from the request.
- **Odd usage and statuses:** a token count that is not a plain non-negative integer counts as 0, and a cost that is not a finite non-negative number is ignored (the price file's applies), so a call always gets its ledger row. Any non-2xx status that is not an error (a redirect, which is not followed) raises `JevError` and costs 0.
- **Cost:** each call is a ledger row (`input_tokens` and `output_tokens`, Jev's `usage.cost`, else the price file). A failed call is a row with the error class and cost 0.
- **Record/replay:** same cassette as the LLM (`typesafe__jev-1.14/<key>.json`); the key covers questions and images. An image counts by its decoded pixels (mode, size, data), not its PNG bytes (2026-12-09, #902): Pillow on the Mac (zlib-ng) and on Linux CI (zlib) write different bytes for the same picture, which made 45 replays miss on CI. `request_key` swaps each `data:image/png` URL for a hash of its pixels before hashing; the recorded request body keeps the PNG bytes. The same hash (`pixel_digest`) is what the committed cutouts' `image_sha256` and the eval-sketch fixture test compare. `tests/jev_letters.py` turns the spike's recorded answers into recordings keyed on the client's own request (`python -m tests.jev_letters`); rebuild them after any change to the request body or to the padded pixels (a Pillow upgrade that changes resampling does). No live call was made for #43.
- **Not yet seen live:** a refusal (see above), and `Scale` and `YesNo` with criteria, which follow the Decisions API types in `langchain_core.decisions`; the tests cover them with hand-written answers. Record one real call each when a module first uses them.
