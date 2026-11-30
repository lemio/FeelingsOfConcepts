// Loaded dataset plus lookup tables derived from it.
// `store` is filled once by initData() and then treated as read-only.

export const store = {
  D: null,          // full projects.json
  M: null,          // D.meta
  themes: [],       // M.themes in palette order
  TI: {},           // theme id -> index (palette slot)
  projById: new Map(),
  personBy: new Map(),
};

export function initData(D) {
  store.D = D;
  store.M = D.meta;
  store.themes = D.meta.themes;
  store.TI = Object.fromEntries(store.themes.map((t, i) => [t.id, i]));
  store.projById = new Map(D.projects.map(p => [p.id, p]));
  store.personBy = new Map(D.people.map(p => [p.name, p]));

  // Text index: titles (name, description, people) are searched before the full post text.
  for (const p of D.projects) {
    p._title = (p.name + ' ' + p.description + ' ' + p.people.join(' ')).toLowerCase();
    p._body = p.posts
      .map(x => x.html.replace(/<[^>]+>/g, ' ').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>'))
      .join(' \n ');
    p._bodyL = p._body.toLowerCase();
  }
}

/** CSS colour for a theme id (categorical palette slot). */
export const col = id => `var(--s${store.TI[id] + 1})`;

/** Year a project was made/shared: its first Slack post, or for list items the "made in" year
 *  (video year, project start, repo created, session date). '' when unknown. */
export const projYear = p => (p.first_date ? p.first_date.slice(0, 4) : p.year ? String(p.year) : '');

/** Short date label + explanation, e.g. ["1987", "video year"] or ["listed 2019", "…"]. */
export function projDate(p) {
  if (p.first_date) return [p.first_date.slice(0, 4), 'first shared on Slack ' + p.first_date];
  if (p.year) return [String(p.year), p.year_source || ''];
  if (p.list_added) return [`listed ${p.list_added.slice(0, 4)}`, `no project date known; added to the list on ${p.list_added}`];
  return ['', ''];
}

/** Decade for the era filter, e.g. "1980s" (from projYear). */
export const projEra = p => (projYear(p) ? `${projYear(p).slice(0, 3)}0s` : '');

/** A Slack project (shared in #share-your-work) or a reference from a curated list. */
export const isReference = p => p.kind === 'reference';

/** Label for a theme id. */
export const themeLabel = id => store.themes[store.TI[id]].label;

/** All themes a project touches (via its ideas), primary theme first. */
export const projThemes = p => [...new Set(p.ideas.map(i => store.M.ideas[i].theme))];

/** Projects similar to p: shared ideas (Jaccard) plus a bonus for shared people. */
export function related(p) {
  return store.D.projects
    .filter(q => q !== p)
    .map(q => {
      const shared = p.ideas.filter(i => q.ideas.includes(i));
      const ppl = p.people.filter(n => q.people.includes(n));
      return { p: q, shared, ppl, score: shared.length / new Set([...p.ideas, ...q.ideas]).size + (ppl.length ? 0.5 : 0) };
    })
    .filter(r => r.score >= 0.5)
    .sort((a, b) => b.score - a.score)
    .slice(0, 12);
}
