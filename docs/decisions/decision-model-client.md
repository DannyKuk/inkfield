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
