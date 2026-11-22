import unittest

from momanyi.species_names import (
    SIMILAR_MIN_SCORE, clean_species_input, normalise, prepare_entry, rank_species,
)

E = prepare_entry
ENTRIES = [
    E(1, 'Grevillea', 'Grevillea robusta'), E(2, 'Eucalyptus', 'Eucalyptus grandis'),
    E(3, 'Acacia xanthophloea'), E(4, 'Neem', 'Azadirachta indica'), E(5, 'Mukau', 'Melia volkensii'),
    E(6, "Murang'a gum"), E(7, 'Cypress', 'Cupressus lusitanica'), E(8, 'Croton', 'Croton megalocarpus'),
]


def top(text, **kwargs):
    return [r['label'] for r in rank_species(text, ENTRIES, **kwargs)]


class CleaningTests(unittest.TestCase):

    def test_spaces_and_first_letter(self):
        self.assertEqual(clean_species_input('  kei   apple '), 'Kei apple')

    def test_later_capitals_and_dots_are_kept(self):
        self.assertEqual(clean_species_input('Olea europaea subsp. cuspidata'), 'Olea europaea subsp. cuspidata')

    def test_rejects_empty_short_numeric_and_long_names(self):
        for bad in (None, '', '   ', 'a', '1234', '!!', 'x' * 101):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    clean_species_input(bad)

    def test_control_characters_are_removed(self):
        self.assertEqual(clean_species_input('Grev\x00illea\n'), 'Grevillea')

    def test_normalise(self):
        self.assertEqual(normalise("  Murang'a  Gum-Tree "), 'murang a gum tree')
        self.assertEqual(normalise('Crótón'), 'croton')


class RankingTests(unittest.TestCase):

    def test_prefix(self):
        self.assertTrue(top('euca')[0].startswith('Eucalyptus'))

    def test_a_word_inside_the_scientific_name(self):
        self.assertTrue(top('robusta')[0].startswith('Grevillea'))

    def test_exact_match_comes_first(self):
        self.assertTrue(top('mukau')[0].startswith('Mukau'))

    def test_misspellings_are_found(self):
        self.assertTrue(top('gravil')[0].startswith('Grevillea'))
        self.assertTrue(top('Gravillea')[0].startswith('Grevillea'))
        self.assertTrue(top('azadirachta indca')[0].startswith('Neem'))

    def test_misspelling_is_marked_similar_and_a_prefix_is_not(self):
        self.assertTrue(rank_species('Gravillea', ENTRIES)[0]['similar'])
        self.assertFalse(rank_species('grev', ENTRIES)[0]['similar'])

    def test_capitals_spaces_punctuation_and_accents_are_ignored(self):
        self.assertTrue(top("  MURANG A  gum ")[0].startswith("Murang'a gum"))
        self.assertTrue(top('Crótón')[0].startswith('Croton'))

    def test_extra_words_after_a_known_name(self):
        self.assertIn('Neem (Azadirachta indica)', top('Neem tree'))

    def test_limit(self):
        self.assertLessEqual(len(rank_species('e', ENTRIES, limit=3)), 3)

    def test_duplicate_guard_catches_near_matches_only(self):
        close = lambda text: rank_species(text, ENTRIES, min_score=SIMILAR_MIN_SCORE)
        self.assertTrue(close('Grevilia robusta'))
        self.assertTrue(close('Gravillea'))
        self.assertEqual(close('Kei apple'), [])
        self.assertEqual(close('Acacia tortilis'), [])      # same genus, different species


if __name__ == '__main__':
    unittest.main()
