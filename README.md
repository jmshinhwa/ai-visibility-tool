AI Visibility Tool: turn saved ChatGPT, Perplexity and Gemini answers into a citation report you can audit.

Run these commands from the repo root with Python 3.10 or newer.

```sh
export PATH="$PWD:$PATH"
aivis report examples/answers/ -o examples/report.html --json
python3 -m json.tool examples/report.json > /dev/null
```

![Real report showing ReadyStack mentions and citations from two dated captures](examples/report.png)

[Open the HTML report](examples/report.html) · [Inspect the saved answers](examples/answers/)

## How it works

Save one answer per file. Use a JSON object like this format example, or put the same JSON metadata between two `---` lines in a Markdown file and place the answer below it instead of using the `answer` field.

```json
{
  "engine": "ChatGPT",
  "prompt": "Which tools offer a public status page?",
  "captured_at": "2026-12-01",
  "brands": ["Example Co"],
  "brand_domains": {"Example Co": ["example.com"]},
  "answer": "The saved answer goes here."
}
```

Use the engine's recorded model in `model` when available. `captured_at` accepts a date or ISO timestamp. The optional `citations` array preserves source URLs exported separately from the answer. Keep the answer text and metadata from the original capture.

The report matches tracked brand names in the answer text without regard to case. Punctuation can separate words in a brand name. A brand is marked cited when a URL uses its configured hostname or a subdomain. Without a configured hostname, citation status is unknown. Use domains you own. A marketplace listing on a shared domain can still appear in the source list.

Inline HTTP(S) links, bare URLs and referenced Markdown source definitions appear alongside explicit citation URLs. Each exact URL counts once per answer, and the same URL can count again in a different answer. The report groups URLs by hostname, ignoring a leading `www.`. Source URLs are printed as text for inspection.

## Limits

The CLI reads files you saved and runs offline. It uses Python's standard library. It does not query AI engines, resolve links, or verify what source pages say. A marker such as `[1]` needs a URL in the saved Markdown or in the exported citations array. Brand matching uses the names you supply and does not infer aliases. Results reflect the capture date and the source information you saved. The two sample answers are historical captures about ReadyStack tools and are included to demonstrate the report.

MIT license · Last updated 2026-12-15 (KST)

Want this run for you on fresh answers? [Open the ReadyStack visibility check and reporting options](https://getreadystack.com/ai-visibility-check/).
