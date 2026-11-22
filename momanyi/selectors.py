"""Database queries and caching used by the views."""
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from . import services
from .models import Tree, TreeSpecies
from .species_names import prepare_entry

_CACHE_KEYS = ('rfms:scorecard:0', 'rfms:scorecard:1')
_SPECIES_KEY = 'rfms:species-index'


def alive_trees():
    """Living, active trees with everything the scorecard needs, in few queries."""
    return (
        Tree.objects.filter(tree_status='alive', is_active=True)
        .exclude(verification_status='rejected')
        .select_related('species', 'county', 'subcounty')
        .prefetch_related('measurements')
    )


def invalidate_scorecard():
    cache.delete_many(list(_CACHE_KEYS))


def get_scorecard():
    """The full scorecard, cached for a few minutes and cleared on any data change."""
    rank_verified_only = bool(getattr(settings, 'RFMS_RANK_VERIFIED_ONLY', False))
    key = f'rfms:scorecard:{int(rank_verified_only)}'
    seconds = getattr(settings, 'RFMS_SCORECARD_CACHE_SECONDS', 300)

    card = cache.get(key) if seconds else None
    if card is None:
        card = services.build_scorecard(
            alive_trees(), today=timezone.localdate(), rank_verified_only=rank_verified_only)
        if seconds:
            cache.set(key, card, seconds)
    return card


def species_entries(use_cache=True):
    """Every species in the form used for fast suggestions. Cached briefly and cleared on any change."""
    seconds = getattr(settings, 'RFMS_SPECIES_CACHE_SECONDS', 60) if use_cache else 0
    entries = cache.get(_SPECIES_KEY) if seconds else None
    if entries is None:
        entries = [prepare_entry(pk, name, scientific)
                   for pk, name, scientific in TreeSpecies.objects.values_list('id', 'name', 'scientific_name')]
        if seconds:
            cache.set(_SPECIES_KEY, entries, seconds)
    return entries


def invalidate_species_index():
    cache.delete(_SPECIES_KEY)