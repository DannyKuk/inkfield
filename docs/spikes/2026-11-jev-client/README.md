# Spike #4: Jev through langchain-typesafe vs our HTTP adapter

Decision: [decision-model-client.md](../../decisions/decision-model-client.md). How to run: the docstring of [`compare.py`](compare.py).

**Setup.** The 28 letter cutouts from the 2026-11 spike, cut again from the stripped samples (the contact sheet matches `08-jev-letter-cutouts.png` pixel for pixel, so the same truth table applies). Same 512 px padding and one call per sketch for both clients, sent to OpenRouter's Decisions API. The clients took turns over 3 rounds ([results.json](results.json)), then the paper sketch had 3 more rounds ([results-repeat.json](results-repeat.json)). That makes 9 scored calls per client, 18 in all.

**langchain-typesafe 0.1.0** (PyPI, 11 Nov 2026; six releases since 17 Sep; source in `langchain-ai/langchain` under `libs/partners/typesafe`):
- It posts to `{base_url}/v1/systemone` with `TYPESAFE_API_KEY`, so OpenRouter needs a shim. The spike overrode the private `_endpoint`. An injected `httpx2` client that rewrites the URL would also work, but that wasn't tested.
- The parsed `ClassifierResponse.usage` keeps the token counts but drops OpenRouter's `cost`. The spike read the cost from the raw response with an `httpx2` response hook.
- Images become assets named `<image:uuid4>`, so two identical calls send different bodies.
- Better than our adapter: typed errors that map onto LangChain's error classes and keep the body out of `str()`, questions validated before sending, and async support.

**Accuracy.** Over plain HTTP, the paper sketch scored 23/23 in 5 of 6 calls and 22/23 in 1. The miss was `tua_10`, a box with a small cross, read as X with p=0.51. Through LangChain it scored 23/23 in 5 of 6 calls and 21/23 in 1. In that call the whole answer drifted: the A and the X were read as "other" and most probabilities dropped a little.

Jev varies over plain HTTP too:
- Byte-identical requests report different input token counts (4785–4797).
- Probabilities move by a few points from run to run.
- The 2026-11 spike got 26/28 over plain HTTP with this exact request, with two confident misses.

18 calls are too few to blame either client.

**Errors** ([errors.json](errors.json)). Each case was sent once through each client:

| Case | Response | Through LangChain |
|---|---|---|
| Wrong key | 401 "User not found." | `TypeSafeAuthenticationError` |
| Unknown model | 400 | `TypeSafeBadRequestError` |
| 160 px image | 400 "Invalid image dimensions." | `TypeSafeBadRequestError` |
| 1 ms timeout | timeout | `TypeSafeAPITimeoutError` |

None of these returned a usage block. LangChain also rejects a malformed `Choice` before sending.

**Spend.** 19 billed calls, $0.011849:

| Run | Calls | Cost |
|---|---|---|
| Probe ([probe.json](probe.json), copied from the console) | 1 | $0.000044 |
| Comparison | 12 | $0.006506 |
| Repeats | 6 | $0.005299 |

The 8 error-case requests returned no usage block and are counted as $0.
