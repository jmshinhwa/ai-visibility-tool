"""Build a local source report from saved AI answers."""

import argparse
from collections import defaultdict
from datetime import datetime
from html import escape, unescape
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

URL = re.compile(r'https?://[^\s<>"\x60]+', re.IGNORECASE)
INLINE = re.compile(
    r'\]\(<?(https?://(?:[^\s<>()]+|\([^\s<>()]*\))+)>?(?=[\s)])',
    re.IGNORECASE,
)
REFERENCE = re.compile(r'^ {0,3}\[([^\]\n]+)\]:[ \t]*<?(https?://\S+)', re.MULTILINE | re.IGNORECASE)


def extract_urls(body):
    definitions = list(REFERENCE.finditer(body))
    text = REFERENCE.sub("", body)
    candidates = [match.group(1) for match in INLINE.finditer(text)]
    text_without_links = INLINE.sub("](", text)
    candidates.extend(match.group() for match in URL.finditer(text_without_links))
    for definition in definitions:
        label, url = definition.groups()
        if re.search(r'\[' + re.escape(label) + r'\]', text, re.IGNORECASE):
            candidates.append(url)
    return candidates


def citation(url):
    url = unescape(url).rstrip('.,;:!?')
    for opening, closing in ('()', '[]', '{}'):
        while url.endswith(closing) and url.count(closing) > url.count(opening):
            url = url[:-1].rstrip('.,;:!?')
    parts = urlsplit(url)
    if parts.scheme not in {'http', 'https'} or not parts.hostname or parts.username is not None or '\\' in url:
        raise ValueError("citation must be an HTTP(S) URL without credentials")
    return {"url": url, "domain": parts.hostname.removeprefix('www.').rstrip('.')}


def read_answer(path):
    raw = path.read_text(encoding='utf-8-sig')
    if path.suffix.lower() == '.json':
        data = json.loads(raw)
    else:
        header = re.fullmatch(r'---\n(.*?)\n---(?:\n(.*))?', raw, re.DOTALL)
        if not header:
            raise ValueError("expected Markdown front matter between --- lines")
        metadata, body = header.groups()
        data = json.loads(metadata)
        if isinstance(data, dict):
            data['answer'] = body or ''
    if not isinstance(data, dict):
        raise ValueError("metadata must be a JSON object")
    for field in ('engine', 'prompt', 'captured_at'):
        if not isinstance(data.get(field), str) or not data[field].strip():
            raise ValueError(f"{field} must be a nonempty string")
    # Python 3.10 accepts offsets in this form after translation of Z.
    datetime.fromisoformat(data['captured_at'].removesuffix('Z') +
                           ('+00:00' if data['captured_at'].endswith('Z') else ''))
    for field in ('model', 'answer'):
        if not isinstance(data.get(field, ''), str):
            raise ValueError(f"{field} must be a string")
    if 'answer' not in data:
        raise ValueError("answer is required, and may be an empty string")
    for field in ('brands', 'citations'):
        values = data.get(field, [] if field == 'citations' else None)
        if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
            raise ValueError(f"{field} must be an array of nonempty strings")
    return data


def analyze(path):
    data = read_answer(path)
    body = data['answer']
    sources = {}
    for url in extract_urls(body) + data.get('citations', []):
        source = citation(url)
        sources[source['url']] = source
    brands = []
    # Remove URLs and link definitions before matching visible brand names.
    wording = URL.sub('', REFERENCE.sub('', body))
    for name in data['brands']:
        words = re.findall(r'[^\W_]+', name.casefold())
        if not words:
            raise ValueError("brand names must contain letters or digits")
        pattern = r'(?<![^\W_])' + r'[\W_]+'.join(map(re.escape, words)) + r'(?![^\W_])'
        domains = data.get('brand_domains', {})
        if not isinstance(domains, dict):
            raise ValueError("brand_domains must be an object")
        hosts = domains.get(name, [])
        if not isinstance(hosts, list) or any(not isinstance(h, str) for h in hosts):
            raise ValueError(f"brand_domains for {name} must be an array of hostnames")
        hosts = {h.lower().removeprefix('www.').rstrip('.') for h in hosts}
        cited = [s['url'] for s in sources.values()
                 if any(s['domain'] == h or s['domain'].endswith('.' + h) for h in hosts)]
        brands.append({"brand": name, "named": bool(re.search(pattern, wording.casefold())),
                       "cited": bool(cited) if hosts else None, "citation_urls": cited})
    return {
        "file": path.name, "engine": data['engine'], "model": data.get('model', ''),
        "prompt": data['prompt'], "captured_at": data['captured_at'], "answer": body,
        "brands_found": [brand['brand'] for brand in brands if brand['named']],
        "tracked_brands": brands, "citations": list(sources.values()),
    }


def build_report(folder):
    answers = []
    counts = defaultdict(lambda: defaultdict(int))
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.suffix.lower() not in {'.md', '.json'}:
            continue
        try:
            answer = analyze(path)
        except ValueError as error:
            raise ValueError(f"{path.name}: {error}") from error
        answers.append(answer)
        for source in answer['citations']:
            counts[source['domain']][answer['captured_at'][:10]] += 1
    if not answers:
        raise ValueError("input folder contains no Markdown or JSON answers")
    domains = [
        {"domain": host, "citation_count": sum(dates.values()), "counts_by_date": dict(sorted(dates.items()))}
        for host, dates in sorted(counts.items(), key=lambda item: (-sum(item[1].values()), item[0]))
    ]
    return {"answers": answers, "domains": domains}


def table(headers, rows, empty):
    headings = ''.join(f'<th scope="col">{escape(label)}</th>' for label in headers)
    body = ''.join('<tr>' + ''.join(f'<td>{escape(str(cell))}</td>' for cell in row) + '</tr>' for row in rows)
    if not body:
        body = f'<tr><td colspan="{len(headers)}">{escape(empty)}</td></tr>'
    return f'<table><thead><tr>{headings}</tr></thead><tbody>{body}</tbody></table>'


def render(report):
    def status(value):
        return {True: 'Yes', False: 'No', None: 'No domain configured'}[value]

    answers = report['answers']
    brands = table(
        ('Captured', 'Engine', 'Answer file', 'Brand', 'Named', 'Cited'),
        [(a['captured_at'][:10], a['engine'], a['file'], b['brand'], status(b['named']), status(b['cited']))
         for a in answers for b in a['tracked_brands']],
        'No tracked brands configured.',
    )
    domains = table(
        ('Domain', 'Citations', 'Captured dates and counts'),
        [(d['domain'], d['citation_count'], ', '.join(f'{day} ({n})' for day, n in d['counts_by_date'].items()))
         for d in report['domains']],
        'No citations in these answers.',
    )
    details = []
    for a in answers:
        heading = escape(a['engine'] + (' · ' + a['model'] if a['model'] else ''))
        sources = table(
            ('Captured', 'Domain', 'Source URL'),
            [(a['captured_at'][:10], c['domain'], c['url']) for c in a['citations']],
            'No citations in this answer.',
        )
        details.append(f"""<article>
<h3>{heading}</h3>
<p class="muted">{escape(a['captured_at'])} · {escape(a['file'])}</p>
<p>{escape(a['prompt'])}</p>
<p><strong>Brands found</strong> {escape(', '.join(a['brands_found']) or 'None')}</p>
{sources}
<details><summary>Read saved answer</summary><pre>{escape(a['answer'])}</pre></details>
</article>""")
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI Visibility Tool | Citation report</title>
<style>
* {{box-sizing:border-box}}
body {{margin:0;background:#f3f5f0;color:#172720;font:16px/1.55 system-ui,sans-serif}}
main {{max-width:1060px;margin:auto;padding:clamp(18px,5vw,60px)}}
h1 {{font-size:clamp(2rem,5vw,3.25rem);line-height:1.1;letter-spacing:-.04em;margin:0}}
h2 {{font-size:1.25rem;margin:26px 0 10px}} h3 {{margin:0}}
.muted, header p {{color:#455850}}
table {{width:100%;border-collapse:collapse;background:#fff;text-align:left;font-size:.9rem}}
th,td {{padding:9px 11px;border-bottom:1px solid #dbe4dd;vertical-align:top;overflow-wrap:anywhere}}
th {{background:#dfece4;color:#183e2a}}
article {{margin:12px 0;padding:16px;background:#fff;border:1px solid #dbe4dd;border-radius:8px}}
pre {{white-space:pre-wrap;overflow-wrap:anywhere}} summary {{margin-top:12px;cursor:pointer}}
@media(max-width:520px) {{th,td {{padding:6px 5px}}}}
</style>
<main>
<header><h1>AI Visibility Tool</h1>
<p>Which brands were named and which sites were cited? &middot; {len(answers)} saved answers</p></header>
<h2>Brand visibility by answer</h2>{brands}
<h2>Citations by domain</h2>{domains}
<h2>Saved answers and sources</h2>{''.join(details)}
</main></html>
"""


def main():
    parser = argparse.ArgumentParser(prog='aivis', description=__doc__)
    subcommands = parser.add_subparsers(dest='command', required=True)
    command = subcommands.add_parser('report', help='report on a folder of saved answers')
    command.add_argument('answers', type=Path)
    command.add_argument('-o', '--output', type=Path, required=True)
    command.add_argument('--json', action='store_true', help='also write a JSON report beside the HTML')
    args = parser.parse_args()
    try:
        output = args.output
        if output.suffix.lower() not in {'.html', '.htm'}:
            raise ValueError("output must end in .html or .htm")
        sidecar = output.with_suffix('.json')
        if args.json and sidecar.resolve().parent == args.answers.resolve():
            raise ValueError("write the JSON report outside the answers folder")
        report = build_report(args.answers)
        output.write_text(render(report), encoding='utf-8')
        if args.json:
            sidecar.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    except (OSError, ValueError) as error:
        parser.exit(2, f'aivis: {error}\n')
    print(f"{len(report['answers'])} answers, {len(report['domains'])} domains → {output}")
    return 0
