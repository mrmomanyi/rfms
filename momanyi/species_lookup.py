"""Finding an existing species from text typed by a person."""
import re

from .models import TreeSpecies


def find_species(text):
    """Match a typed name against common and scientific names, ignoring capitals.

    Also understands the 'Common name (Scientific name)' form shown in the suggestions.
    Returns a TreeSpecies, or None when nothing matches.
    """
    from django.db.models import Q

    exact = TreeSpecies.objects.filter(Q(name__iexact=text) | Q(scientific_name__iexact=text)).first()
    if exact:
        return exact
    bracketed = re.match(r'^(.+?)\s*\((.+)\)$', text)
    if bracketed:
        common, scientific = bracketed.group(1).strip(), bracketed.group(2).strip()
        return (TreeSpecies.objects.filter(scientific_name__iexact=scientific).first()
                or TreeSpecies.objects.filter(name__iexact=common).first())
    return None