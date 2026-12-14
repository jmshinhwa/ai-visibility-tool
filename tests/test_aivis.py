import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import aivis


class VisibilityTests(unittest.TestCase):
    def setUp(self):
        scratch = Path(__file__).resolve().parents[2] / '.scratch'
        scratch.mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def write(self, body='', filename='answer.json', **extras):
        data = {
            'engine': 'Perplexity', 'model': 'sonar', 'captured_at': '2026-04-03',
            'prompt': 'Which tools?', 'brands': ['Example Co'], 'answer': body,
        }
        data.update(extras)
        path = self.folder / filename
        if path.suffix == '.md':
            body = data.pop('answer')
            path.write_text(f'---\n{json.dumps(data)}\n---\n{body}', encoding='utf-8')
        else:
            path.write_text(json.dumps(data), encoding='utf-8')
        return path

    def test_json_metadata(self):
        row = aivis.analyze(self.write('Example Co.', captured_at='2026-04-03T16:15:00Z'))
        self.assertEqual((row['engine'], row['model'], row['prompt'], row['captured_at']),
                         ('Perplexity', 'sonar', 'Which tools?', '2026-04-03T16:15:00Z'))

    def test_markdown_metadata(self):
        row = aivis.analyze(self.write('body\n', filename='answer.md'))
        self.assertEqual(row['answer'], 'body\n')

    def test_links_bare_urls_and_balanced_punctuation(self):
        row = aivis.analyze(self.write(
            '[link](https://WWW.Example.org/page_(topic) "Title"), '
            '<https://example.org/page_(topic)> and (https://other.org/?a=1&b=2).'
        ))
        self.assertEqual([c['domain'] for c in row['citations']],
                         ['example.org', 'example.org', 'other.org'])
        self.assertEqual(row['citations'][0]['url'], 'https://WWW.Example.org/page_(topic)')
        self.assertEqual(row['citations'][2]['url'], 'https://other.org/?a=1&b=2')

    def test_footnote_and_reference_links(self):
        row = aivis.analyze(self.write(
            'Evidence[^1] and [source][ref].\n\n'
            '[^1]: https://notes.example/source\n'
            '[ref]: <https://references.example/source> "Reference"\n'
            '[unused]: https://unused.example\n'
        ))
        self.assertEqual([c['domain'] for c in row['citations']],
                         ['notes.example', 'references.example'])

    def test_brand_case_punctuation_and_domain_boundary(self):
        row = aivis.analyze(self.write(
            'See EXAMPLE—co. Acmes and https://ignored.example/hidden-brand .',
            brands=['Example Co', 'Acme', 'Hidden Brand'],
            brand_domains={'Example Co': ['example.org'], 'Acme': ['acme.example']},
            citations=['https://docs.example.org/guide', 'https://acme.example.fake.org/'],
        ))
        self.assertEqual(row['brands_found'], ['Example Co'])
        self.assertEqual([b['cited'] for b in row['tracked_brands']], [True, False, None])

    def test_empty_answer(self):
        row = aivis.analyze(self.write(filename='empty.md'))
        self.assertEqual((row['answer'], row['brands_found'], row['citations']), ('', [], []))

    def test_answer_with_zero_citations(self):
        self.write('Example Co. was named.')
        report = aivis.build_report(self.folder)
        self.assertEqual(report['domains'], [])
        self.assertIn('No citations in this answer.', aivis.render(report))

    def test_report_counts_distinct_urls_per_answer_and_retains_dates(self):
        self.write('https://example.org/a https://example.org/a',
                   citations=['https://example.org/a', 'https://example.org/b'])
        self.write('https://example.org/a', filename='other.json', captured_at='2026-04-04')
        self.assertEqual(aivis.build_report(self.folder)['domains'], [
            {'domain': 'example.org', 'citation_count': 3,
             'counts_by_date': {'2026-04-03': 2, '2026-04-04': 1}},
        ])

    def test_html_escapes_saved_text_and_metadata(self):
        self.write('<script>alert(1)</script>', prompt='<img src=x onerror=alert(1)>')
        html = aivis.render(aivis.build_report(self.folder))
        self.assertNotIn('<script>', html)
        self.assertNotIn('<img src=x', html)
        self.assertIn('&lt;script&gt;', html)

    def test_cli_writes_both_outputs_and_reports_bad_file(self):
        self.write('https://example.org')
        output = self.folder.parent / f'{self.folder.name}.html'
        self.addCleanup(output.unlink, missing_ok=True)
        self.addCleanup(output.with_suffix('.json').unlink, missing_ok=True)
        cli = Path(aivis.__file__).with_name('aivis')
        command = [sys.executable, str(cli), 'report', str(self.folder), '-o', str(output), '--json']
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('example.org', output.read_text())
        self.assertEqual(json.loads(output.with_suffix('.json').read_text())['domains'][0]['citation_count'], 1)
        self.write(filename='bad.json', captured_at='yesterday')
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn('bad.json', result.stderr)
