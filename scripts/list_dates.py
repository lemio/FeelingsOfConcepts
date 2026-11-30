"""Find dates for the curated-list reference items (rule-based, no guessing).

For every item we record what is known, each with its source:
  year            best available "made in" year (see order below), and year_source
  list_added      date the entry was added to its list (git blame of the list's README / files)
  repo_created    GitHub repository creation date      (gh api repos/<owner>/<repo>)
  repo_pushed     last push to that repository          (same call)
  event_date      Papers We Love session date

Order used for `year`: video year (Classic HCI demos) > project start (FoC sheet) >
repo created > Papers We Love session > Whole Code Catalog edition (2019-09-09) > added to list.

Output: data/work/list_dates.json  {item id: {...}}
"""
import paths  # sets cwd to data/work and defines repo paths
import json
import os
import re
import subprocess

ITEMS = json.load(open('list_items.json'))
CACHE = 'list_dates_cache.json'
cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
CATALOG_DATE = '2019-09-09'   # "Edition 1, September 9, 2019" on feelingof.com/catalog
MONTHS = {m: i + 1 for i, m in enumerate('january february march april may june july august september october november december'.split())}


def gh_json(args):
    r = subprocess.run(['gh', 'api'] + args, capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


def repo_dates(url):
    m = re.match(r'https?://github\.com/([^/]+)/([^/#?]+?)(?:\.git)?/?(?:$|[#?])', url or '')
    if not m:
        return None
    key = f'repo:{m.group(1)}/{m.group(2)}'.lower()
    if key not in cache:
        d = gh_json([f'repos/{m.group(1)}/{m.group(2)}'])
        cache[key] = {'created': d['created_at'][:10], 'pushed': (d.get('pushed_at') or '')[:10]} if d else None
    return cache[key]


def blame(owner, name, branch, path):
    """[(start_line, end_line, committed_date)] for a file, via the GraphQL blame API."""
    key = f'blame:{owner}/{name}/{path}'
    if key not in cache:
        q = ('query($o:String!,$n:String!,$b:String!,$p:String!){repository(owner:$o,name:$n){ref(qualifiedName:$b)'
             '{target{... on Commit{blame(path:$p){ranges{startingLine endingLine commit{committedDate}}}}}}}}')
        d = gh_json(['graphql', '-f', f'query={q}', '-F', f'o={owner}', '-F', f'n={name}', '-F', f'b={branch}', '-F', f'p={path}'])
        ranges = d['data']['repository']['ref']['target']['blame']['ranges'] if d else []
        cache[key] = [(r['startingLine'], r['endingLine'], r['commit']['committedDate'][:10]) for r in ranges]
    return cache[key]


def added_date(text_lines, ranges, needle):
    """Commit date of the first line that contains the item's URL (or name)."""
    for i, line in enumerate(text_lines, start=1):
        if needle and needle in line:
            for a, b, d in ranges:
                if a <= i <= b:
                    return d
    return None


LIST_FILES = {
    # list key: (owner, repo, branch, [(local copy, path in repo)])
    'vp-codex': ('ivyreese', 'visual-programming-codex', 'main',
                 [(f'lists/codex-{n}.md', f'{n}.md') for n in
                  ('implementations', 'inspirations', 'galleries', 'communities', 'reflections')]),
    'mind-bicycles': ('pel-daniel', 'mind-bicycles', 'master', [('lists/mind-bicycles.md', 'README.md')]),
}


def pwl_dates():
    """Session dates from the Past events table; rows without a year get it from the row
    above (the table is newest first, so the year drops when the month number increases)."""
    s = open('lists/pwl-edu.md').read().split('### Past events', 1)[1].split('### Contact', 1)[0]
    out, year, prev_month = {}, None, None
    for row in s.splitlines():
        cells = [c.strip() for c in row.strip().strip('|').split('|')]
        if len(cells) < 3 or not re.match(r'\d', cells[0]):
            continue
        m = re.match(r'(\d+)\w*\s+(\w+)(?:\s+(\d{4}))?', cells[0])
        if not m:
            continue
        month = MONTHS.get(m.group(2).lower())
        if m.group(3):
            year = int(m.group(3))
        elif prev_month and month and month > prev_month:
            year -= 1                     # crossed into the previous year
        prev_month = month
        paper = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', cells[2]).strip()
        if year and month:
            out[paper] = f'{year}-{month:02d}-{int(m.group(1)):02d}'
    return out


def main():
    files = {}
    for key, (owner, repo, branch, pairs) in LIST_FILES.items():
        for local, path in pairs:
            files.setdefault(key, []).append((open(local).read().splitlines(), blame(owner, repo, branch, path)))
    pwl = pwl_dates()
    out = {}
    for it in ITEMS:
        d = {}
        keys = [l['list'] for l in it['lists']]
        # date added to a list (earliest over the lists it is on)
        added = []
        for k in keys:
            for lines, ranges in files.get(k, []):
                a = added_date(lines, ranges, it.get('url')) or added_date(lines, ranges, f'[{it["name"]}]')
                if a:
                    added.append(a)
        if 'catalog' in keys:
            added.append(CATALOG_DATE)
        if added:
            d['list_added'] = min(added)
        rd = repo_dates(it.get('github')) or repo_dates(it.get('url'))
        if rd:
            d['repo_created'], d['repo_pushed'] = rd['created'], rd['pushed']
        if 'pwl-edu' in keys and it['name'] in pwl:
            d['event_date'] = pwl[it['name']]
        # best "made in" year
        if it.get('year') and 'classic-ux' in keys:
            d['year'], d['year_source'] = it['year'], 'video year'
        elif it.get('year'):
            d['year'], d['year_source'] = it['year'], 'project start (FoC sheet)'
        elif d.get('repo_created'):
            d['year'], d['year_source'] = int(d['repo_created'][:4]), 'GitHub repository created'
        elif d.get('event_date'):
            d['year'], d['year_source'] = int(d['event_date'][:4]), 'Papers We Love session'
        # no "made in" year otherwise: the date an entry was added to a list says nothing about
        # when the project was made (most Codex entries were added in one 2019 commit), so it
        # stays a separate `list_added` field and the item has no `year`.
        out[it['id']] = d
    json.dump(cache, open(CACHE, 'w'), indent=1)
    json.dump(out, open('list_dates.json', 'w'), indent=1)
    from collections import Counter
    print('items with a made-in year:', sum(1 for v in out.values() if 'year' in v), 'of', len(out))
    print(Counter(v.get('year_source', 'none') for v in out.values()))
    ys = sorted(v['year'] for v in out.values() if 'year' in v)
    print('year range', ys[0], '-', ys[-1], '| before 2018:', sum(1 for y in ys if y < 2018), '| 2018+:', sum(1 for y in ys if y >= 2018))


if __name__ == '__main__':
    main()
