"""Import the projects/links mentioned on community-curated lists, merge duplicates, and match
them against the projects already in the dataset. Rule-based (no AI judgement).

Sources (saved copies in data/work/lists/, fetched by the commands in the README):
  catalog        https://feelingof.com/catalog/                (Whole Code Catalog, Steve Krouse)
  classic-ux     https://jackrusher.com/classic-ux/            (Classic HCI demos, Jack Rusher)
  pwl-edu        https://github.com/papers-we-love/edu         (Papers We Love Education)
  vp-codex       https://github.com/ivyreese/visual-programming-codex (Ivy Reese)
  mind-bicycles  https://github.com/pel-daniel/mind-bicycles   (Daniel Garcia)
  foc-sheet      FoC member projects spreadsheet (Google Sheets, exported as CSV)

Output:
  data/work/list_items.json       new reference items (not already in the dataset)
  data/work/list_matches.json     list entries that duplicate an existing project (id -> lists)
  data/work/list_duplicates.txt   human-readable duplicate report
"""
import paths  # sets cwd to data/work and defines repo paths
import csv
import html
import json
import re
from urllib.parse import urlparse, parse_qs

L = 'lists/'
LISTS = {
    'catalog': ('Whole Code Catalog', 'https://feelingof.com/catalog/'),
    'classic-ux': ('Classic HCI demos', 'https://jackrusher.com/classic-ux/'),
    'pwl-edu': ('Papers We Love: Education', 'https://github.com/papers-we-love/edu'),
    'vp-codex': ('Visual Programming Codex', 'https://github.com/ivyreese/visual-programming-codex'),
    'mind-bicycles': ('Mind Bicycles', 'https://github.com/pel-daniel/mind-bicycles'),
    'foc-sheet': ('FoC member projects sheet', 'https://docs.google.com/spreadsheets/d/12sTu7RT-s_QlAupY1v-3DfI1Mm9NEX5YMWWTDAKHLfc/edit?gid=0#gid=0'),
}
CODEX_RAW = 'https://raw.githubusercontent.com/ivyreese/visual-programming-codex/main/'
MD_LINK = re.compile(r'\[([^\]]+)\]\((https?://[^)\s]+)\)')


def is_video(u):
    return bool(re.search(r'youtube\.com/watch|youtu\.be/|vimeo\.com/\d|\.mp4$', u or ''))


def item(name, url, lst, section='', **kw):
    return dict(name=html.unescape(name).strip(), url=url, lists=[{'list': lst, 'section': section}],
                description=kw.get('description', ''), people=kw.get('people', []), year=kw.get('year'),
                video=kw.get('video'), github=kw.get('github'), image=kw.get('image'), tags=kw.get('tags', []),
                kind=kw.get('kind', 'project'))


# ---------- parsers ---------------------------------------------------------------------------

def parse_catalog():
    s = open(L + 'catalog-observable.js').read()
    out = []
    for title, tags, slug in re.findall(r"\{ 'title': '([^']+)', tags: \[([^\]]*)\], slug: '([^']+)'\}", s):
        out.append(item(title, f'https://feelingof.com/catalog/{slug}.html', 'catalog',
                        tags=re.findall(r"'([^']+)'", tags), kind='review',
                        description=f'Review in the Whole Code Catalog (Steve Krouse, 2019).'))
    return out


def parse_classic_ux():
    s = re.sub(r'\s+', ' ', open(L + 'classic-ux.html').read())
    out = []
    for tags, title, url, desc, credit in re.findall(
            r'<div class="standard-dialog" data-tags="([^"]*)"><h4>(.*?)<a href="([^"]+)" title="Watch">.*?</h4><p>(.*?)</p><p>(.*?)</p></div>', s):
        tags = tags.split('|')
        year = next((int(t) for t in tags if t.isdigit()), None)
        desc = html.unescape(re.sub(r'<[^>]+>', '', desc)).strip()
        people = [p.strip() for p in re.split(r',| and ', re.sub(r',?\s*\d{4}\.?\s*$', '', html.unescape(re.sub(r'<[^>]+>', '', credit)))) if p.strip()]
        out.append(item(re.sub(r'<[^>]+>', '', title), url, 'classic-ux', video=url, year=year, people=people,
                        tags=[t for t in tags if not t.isdigit()], description=desc, kind='demo video'))
    return out


def parse_pwl():
    s = open(L + 'pwl-edu.md').read()
    past = s.split('### Past events', 1)[1].split('### Contact', 1)[0]
    out = []
    for row in past.splitlines():
        cells = [c.strip() for c in row.strip().strip('|').split('|')]
        if len(cells) < 3 or set(cells[0]) <= set('-: ') or cells[0].startswith('Date'):
            continue
        presenter = [n for n, _ in MD_LINK.findall(cells[1])] or [re.sub(r'\[|\]|\(.*?\)', '', cells[1]).strip()]
        m = MD_LINK.search(cells[2])
        paper = m.group(1) if m else cells[2]
        url = m.group(2) if m else (MD_LINK.search(cells[3]).group(2) if len(cells) > 3 and MD_LINK.search(cells[3]) else '')
        rec = MD_LINK.search(cells[4]) if len(cells) > 4 else None
        if paper:
            out.append(item(paper, url, 'pwl-edu', people=[p for p in presenter if p], kind='paper',
                            video=rec.group(2) if rec and is_video(rec.group(2)) else None,
                            description=f'Paper discussed at Papers We Love: Education ({cells[0].split("/")[0].strip()}).'))
    return out


def parse_codex_headings(fname, section):
    s = open(L + fname).read()
    out, cur, pending_img = [], None, None
    for line in s.splitlines():
        img = re.match(r'!\[[^\]]*\]\((assets/[^)]+)\)', line.strip())
        if img:
            pending_img = CODEX_RAW + img.group(1)
            continue
        h = re.match(r'^#{1,3} (?:★ )?\[([^\]]+)\]\((https?://[^)]+)\)', line)
        if h:
            cur = item(h.group(1), h.group(2), 'vp-codex', section, image=pending_img)
            pending_img = None
            out.append(cur)
            continue
        if not cur:
            continue
        if line.startswith('By '):
            cur['people'] += [n for n, _ in MD_LINK.findall(line)] or [line[3:].strip()]
        elif line.startswith('> ') and not cur['description']:
            cur['description'] = re.sub(MD_LINK, r'\1', line[2:]).strip()
        else:
            for t, u in MD_LINK.findall(line):
                if is_video(u) and not cur['video']:
                    cur['video'] = u
                elif 'github.com' in u and not cur['github']:
                    cur['github'] = u
    return out


def parse_codex_reflections():
    s = open(L + 'codex-reflections.md').read()
    out, person = [], None
    for line in s.splitlines():
        h = re.match(r'^## (?:\[([^\]]+)\]\([^)]+\)|(.+))$', line)
        if h:
            person = (h.group(1) or h.group(2)).strip()
            continue
        b = re.match(r'^\* (?:([\w ]+): )?\[([^\]]+)\]\((https?://[^)]+)\)', line)
        if b and person:
            kind = (b.group(1) or 'link').lower()
            out.append(item(b.group(2), b.group(3), 'vp-codex', 'Reflections', people=[person], kind=kind,
                            video=b.group(3) if is_video(b.group(3)) else None))
        elif line.startswith('    * ') and out and not out[-1]['description'] and not line.strip('* ').startswith(('[', '>')):
            out[-1]['description'] = re.sub(MD_LINK, r'\1', line.strip()[2:]).strip()
    return out


def parse_mind_bicycles():
    s = open(L + 'mind-bicycles.md').read()
    out, section = [], ''
    for line in s.splitlines():
        h = re.match(r'^## (.+)$', line)
        if h:
            section = h.group(1).strip()
            continue
        if not line.startswith('- [') or section.lower().startswith('table of contents'):
            continue
        links = MD_LINK.findall(line)
        if not links:
            continue
        name, url = links[0]
        desc = re.sub(r'^.*?\)\.?\s*', '', re.sub(r'(\s*/\s*\[[^\]]+\]\([^)]+\))+', '', line), count=1).strip()
        video = next((u for t, u in links[1:] if is_video(u) or 'video' in t.lower()), None)
        gh = next((u for t, u in links if 'github.com' in u), None)
        out.append(item(name, url, 'mind-bicycles', section, description=desc, video=video, github=gh))
    return out


def parse_sheet():
    rows = list(csv.reader(open(L + 'sheet.csv')))
    by = {r[1].split('\n')[0].strip(): r[2:] for r in rows if len(r) > 2}
    names = by.get('Project', [])
    out = []
    for i, name in enumerate(names):
        if not name.strip():
            continue
        g = lambda k: next((v[i].strip() for kk, v in by.items() if kk.startswith(k) and i < len(v)), '')
        url = re.search(r'https?://\S+', g('URL') or '')
        gh = re.search(r'https?://\S+', g('Github URL') or '')
        yr = re.search(r'(19|20)\d\d', g('Year project'))
        tags = [k for k in ('Live programming', "It's a programming language", "It's an IDE", "It's an OS", 'Web-based')
                if g(k).lower().startswith('yes')]
        out.append(item(re.sub(r'\s*\((?:not FoC\??|.*?formerly.*?|was .*?)\)', '', name).strip(),
                        (url.group(0) if url else (gh.group(0) if gh else '')).rstrip(').,'), 'foc-sheet',
                        people=[p.strip() for p in re.split(r',|&| and ', g('Primary dev')) if p.strip()][:6],
                        description=g('Unique Selling') or g('Most unusual'), year=int(yr.group(0)) if yr else None,
                        github=gh.group(0).rstrip(').,') if gh else None, tags=tags,
                        aliases=re.findall(r'\((?:was|formerly)\s+([^)]+)\)', name)))
        out[-1]['aliases'] = re.findall(r'\((?:was|formerly)\s+([^)]+)\)', name)
    return out


# ---------- ideas (deterministic keyword rules) -------------------------------------------------

IDEA_RULES = [
    ('3D', r'\b(3d|vr|virtual reality|\bar\b|augmented reality|head tracking)\b'),
    ('VIS', r'node|wire|visual|block|diagram|flow-based|graphical|blueprint'),
    ('CANVAS', r'canvas|spatial|zoom'),
    ('LIVE', r'\blive\b|immediate|repl\b|reactive'),
    ('UNDER', r'debug|code visuali|inspector|trace|code (editor|explor|browser)|understanding'),
    ('STRUCT', r'structur|projectional'),
    ('FORMAL', r'\btype|proof|logic|constraint|datalog|formal'),
    ('EUP', r'end-user|nocode|no-code|spreadsheet|wysiwyg|by example|by demonstration|hypercard|interface builder'),
    ('MALL', r'malleable|smalltalk|\bos\b|operating system|personal comput|desktop'),
    ('COLLAB', r'collaborat|groupware|multiplayer|local-first|crdt|version control'),
    ('DATA', r'dataflow|data science|database|\bquery|reactive|chart|data viz|data visuali'),
    ('NB', r'notebook|literate'),
    ('THINK', r'thought|notes|hypertext|knowledge|outlin|writing|browser'),
    ('ART', r'music|\bart\b|synth|audio|generative|drawing|graphics|animation|design tool'),
    ('GAME', r'\bgame|play\b|puzzle'),
    ('HW', r'tangible|hardware|gesture|robot|physical|handheld|pen\b|tablet'),
    ('AI', r'\bai\b|machine learning|\bml\b|llm|neural'),
    ('EDU', r'educat|teach|learn|kids|children|school|student'),
    ('LANG', r'language|esolang|compiler|programming langua'),
    ('ESSAY', r'talk|article|paper|essay|history|critic|blog'),
    ('COMM', r'communit|forum|gallery|catalog|collection|bibliograph|reddit|list of'),
]
DEFAULT_IDEA = {'vp-codex': 'VIS', 'classic-ux': 'ESSAY', 'pwl-edu': 'EDU', 'catalog': 'EUP',
                'mind-bicycles': 'VIS', 'foc-sheet': 'LANG'}
AUDIENCE = {'vp-codex': ['dev', 'res'], 'classic-ux': ['res'], 'pwl-edu': ['edu', 'res'], 'catalog': ['dev', 'user'],
            'mind-bicycles': ['dev', 'res'], 'foc-sheet': ['dev']}


def ideas_for(it):
    text = ' '.join([it['name'], it['description'], ' '.join(it['tags']), ' '.join(l['section'] for l in it['lists']), it['kind']]).lower()
    found = [k for k, rx in IDEA_RULES if re.search(rx, text)]
    first = DEFAULT_IDEA[it['lists'][0]['list']]
    if it['lists'][0]['list'] in ('vp-codex', 'pwl-edu') and first in found:
        found.remove(first)
        found.insert(0, first)                       # these lists are *about* this idea
    return (found or [first])[:4]


# ---------- duplicates ------------------------------------------------------------------------

def norm_url(u):
    if not u:
        return ''
    p = urlparse(u.strip())
    host = p.netloc.lower().removeprefix('www.').removeprefix('m.')
    path = p.path.rstrip('/').lower()
    if host in ('youtube.com', 'youtu.be'):
        vid = parse_qs(p.query).get('v', [path.strip('/')])[0]
        return 'youtube:' + vid
    if host == 'github.com' and (path.count('/') <= 2 or re.match(r'^/[^/]+/[^/]+/(tree|blob)/(main|master)/?$', path)):
        path = '/'.join(path.split('/')[:3])        # the repository itself -> owner/repo
        # deeper links (discussions, issues, sub-folders) keep their full path
    path = re.sub(r'/(index\.html?)$', '', path)
    if not path and p.fragment:                     # one-page sites: wiki.xxiivv.com/#orca vs #riven
        path = '#' + p.fragment.lower()
    return host + path


def norm_name(n):
    n = re.sub(r'\(.*?\)', '', n.lower())
    return re.sub(r'[^a-z0-9]', '', n)


def urls_of(x):
    # identity = the item's own link and repo; a video can be a related demo (e.g. Origami's
    # entry links the PA3D demo), so videos are not used to decide that two entries are the same
    return {norm_url(u) for u in (x.get('url'), x.get('github'), x.get('github_url'), x.get('demo_url')) if u} - {''}


# Same project under a different name (checked by hand from a name-containment report;
# e.g. "Apparatus" vs "Apparatus with Magnets" are different projects and are NOT listed here).
SAME_AS = {'beads': 'beads', 'dark': 'darklang', 'mindbicycles': 'mind-bicycles'}

GENERIC_HOSTS = {'twitter.com', 'medium.com', 'github.com', 'en.wikipedia.org', 'docs.google.com'}


def main():
    raw = (parse_catalog() + parse_classic_ux() + parse_pwl() + parse_mind_bicycles() + parse_sheet()
           + parse_codex_headings('codex-implementations.md', 'Implementations')
           + parse_codex_headings('codex-inspirations.md', 'Inspirations')
           + parse_codex_headings('codex-galleries.md', 'Galleries')
           + parse_codex_headings('codex-communities.md', 'Communities')
           + parse_codex_reflections())
    report = [f'{len(raw)} entries read from {len(LISTS)} lists']

    # 1) merge duplicates across/within lists (same URL or same name)
    merged = []
    for it in raw:
        keys_u, key_n = urls_of(it), norm_name(it['name'])
        hit = next((m for m in merged if (keys_u & urls_of(m)) or (len(key_n) > 3 and key_n == norm_name(m['name']))), None)
        if hit:
            report.append(f'list duplicate: "{it["name"]}" ({it["lists"][0]["list"]}) = "{hit["name"]}" ({", ".join(l["list"] for l in hit["lists"])})')
            hit['lists'] += [l for l in it['lists'] if l not in hit['lists']]
            for k in ('url', 'video', 'github', 'image', 'year', 'description'):
                hit[k] = hit[k] or it[k]
            hit['people'] = list(dict.fromkeys(hit['people'] + it['people']))
            hit['tags'] = list(dict.fromkeys(hit['tags'] + it['tags']))
        else:
            merged.append(it)

    # 2) match against existing dataset projects (URL, GitHub, video, or name / alias)
    D = json.load(open(paths.DATASET))
    existing = [p for p in D['projects'] if p.get('kind', 'slack') == 'slack' or 'posts' in p and p['posts']]
    ex_urls = {}
    for p in existing:
        # only the project's own link and demo: videos/repos mentioned in posts can belong to others
        for u in {norm_url(p.get('url')), norm_url(p.get('demo_url'))} - {''}:
            if u.split('/')[0] not in GENERIC_HOSTS or u.count('/') >= 2:
                ex_urls.setdefault(u, p['id'])
    ex_names = {}
    for p in existing:
        for part in re.split(r'\s*/\s*|\s*&\s*', p['name']):
            if len(norm_name(part)) > 3:
                ex_names.setdefault(norm_name(part), p['id'])
    matches, new = {}, []
    for it in merged:
        names = [it['name']] + it.get('aliases', [])
        pid = next((SAME_AS[norm_name(n)] for n in names if norm_name(n) in SAME_AS), None)
        pid = pid or next((ex_names[norm_name(n)] for n in names if norm_name(n) in ex_names), None)   # exact name first
        pid = pid or next((ex_urls[u] for u in urls_of(it) if u in ex_urls), None)
        if pid:
            matches.setdefault(pid, []).extend(it['lists'])
            report.append(f'already in dataset: "{it["name"]}" ({", ".join(l["list"] for l in it["lists"])}) -> {pid}')
        else:
            new.append(it)

    used = {p['id'] for p in D['projects']}
    for it in new:
        base = 'list-' + (re.sub(r'[^a-z0-9]+', '-', it['name'].lower()).strip('-')[:40] or 'item')
        i, pid = 2, base
        while pid in used:
            pid, i = f'{base}-{i}', i + 1
        used.add(pid)
        it['id'] = pid
        it['ideas'] = ideas_for(it)
        it['audience'] = AUDIENCE[it['lists'][0]['list']]
        it.pop('aliases', None)

    json.dump(new, open('list_items.json', 'w'), indent=1, ensure_ascii=False)
    json.dump(matches, open('list_matches.json', 'w'), indent=1)
    json.dump({k: {'name': v[0], 'url': v[1]} for k, v in LISTS.items()}, open('list_sources.json', 'w'), indent=1)
    report.insert(1, f'{len(merged)} unique after merging list duplicates; {len(matches)} match existing projects; {len(new)} new items')
    open('list_duplicates.txt', 'w').write('\n'.join(report) + '\n')
    print('\n'.join(report[:2]))
    for k in LISTS:
        print(f'  {k}: {sum(1 for it in raw if it["lists"][0]["list"] == k)} entries')


if __name__ == '__main__':
    main()
