"""
Species names: tidying what a person typed, and ranking suggestions.

No Django imports, so it can be tested on its own.
"""
import re
import unicodedata
from difflib import SequenceMatcher

SIMILAR_MIN_SCORE = 48     # a typed name this close to an existing one triggers "Did you mean...?"
SUGGEST_MIN_SCORE = 45     # lowest score shown in the suggestion list


def clean_species_input(value):
    """Return the tidied name, or raise ValueError with a message to show the person."""
    printable = ''.join(ch for ch in (value or '') if ch.isprintable())
    text = ' '.join(printable.split())
    if len(text) < 2:
        raise ValueError('Please type the tree species name.')
    if len(text) > 100:
        raise ValueError('The species name is too long (100 characters at most).')
    if not any(ch.isalpha() for ch in text):
        raise ValueError('The species name must contain letters.')
    return text[0].upper() + text[1:]


def normalise(text):
    """Lower case, no accents, punctuation turned into spaces: "Murang'a Gum-Tree" -> "murang a gum tree"."""
    decomposed = unicodedata.normalize('NFKD', text or '')
    plain = ''.join(ch for ch in decomposed if not unicodedata.combining(ch))
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', plain.lower()).split())


def prepare_entry(species_id, name, scientific=''):
    """Pre-compute the plain forms once, so each keystroke only has to compare."""
    return (species_id, name, scientific or '', normalise(name), normalise(scientific))


def label_for(name, scientific):
    if scientific and scientific.lower() != name.lower():
        return f'{name} ({scientific})'
    return name


def match_score(q, t):
    """How well the typed text q matches the candidate t (both already normalised). 0 means no match.

    100 exact | about 90 starts with it | 82 a word starts with it | 72 contains it |
    65 the candidate is inside what was typed | 45 to 60 similar spelling
    """
    if not q or not t:
        return 0
    if t == q:
        return 100
    if t.startswith(q):
        return 92 - min(len(t) - len(q), 20) * 0.2
    words = t.split()
    if any(w.startswith(q) for w in words):
        return 82
    if q in t:
        return 72
    if len(t) >= 4 and t in q:
        return 65
    if len(q) < 3:
        return 0

    best = 0.0
    for candidate in words + [t]:
        part = candidate[:len(q)] if len(candidate) > len(q) else candidate
        if abs(len(part) - len(q)) > 2:
            continue
        if part[0] != q[0] and part[1:2] != q[1:2]:
            continue                       # a typo rarely changes both of the first two letters
        matcher = SequenceMatcher(None, q, part)
        if matcher.real_quick_ratio() < 0.75 or matcher.quick_ratio() < 0.75:
            continue
        best = max(best, matcher.ratio())
    return 60 * best if best >= 0.75 else 0


def rank_species(query, prepared, limit=8, min_score=SUGGEST_MIN_SCORE):
    """Best matches first. `prepared` comes from prepare_entry. Each result is a dict.

    'similar' is True when the match is by similar spelling or containment rather than by the start of a word.
    """
    q = normalise(query)
    scored = []
    for species_id, name, scientific, norm_name, norm_sci in prepared:
        score = max(match_score(q, norm_name), match_score(q, norm_sci))
        if score >= min_score:
            scored.append((score, name, species_id, scientific))
    scored.sort(key=lambda item: (-item[0], len(item[1]), item[1].lower()))
    return [
        {'id': species_id, 'label': label_for(name, scientific), 'score': round(score, 1), 'similar': score < 70}
        for score, name, species_id, scientific in scored[:limit]
    ]