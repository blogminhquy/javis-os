"""Actual SQL/Fernet/source owners; synthetic fixtures prove no native readiness."""
from _paths import ROOT, SERVER  # noqa: F401

import copy
import json
import sqlite3
import unittest
from contextlib import closing

import improvement_store as IM

import _recipe_view_fixture as fixture


class RecipeViewReferenceTests(fixture.RecipeViewFixture):
    async def test_current_ten_archives_all_actual_view_before_after_refs_without_promoting_grade(self):
        archive, actual, generation = await self.completed_views()
        saved = self.capture_view(archive, generation, 'archive-view-current-ten')
        manifest = json.loads(self.assets.blobs.read(self.owner.brain_id, saved['manifest_hash']))
        expected = set(actual) | {ref['trial_id'] for ref in manifest['source_basis']['preparation']['result_refs']}
        self.assertEqual(expected, {ref['trial_id'] for ref in manifest['trial_refs']})
        self.assertEqual(manifest['verdict'], 'confounded')
        self.assertFalse(manifest['confidence_basis']['business_proof'])
        self.assertEqual(manifest['confidence_basis']['transfer'], 'unverified')
        with closing(self.assets.store._conn()) as connection:
            normalized = [dict(row) for row in connection.execute('SELECT * FROM improvement_recipe_trial_refs ORDER BY position')]
            for position, ref in enumerate(manifest['trial_refs']):
                self.assertEqual(normalized[position], {'recipe_id': saved['recipe_id'], 'brain_id': self.owner.brain_id,
                    'position': position, **{key: value for key, value in ref.items() if key != 'request_hash'}})
            self.assertEqual(connection.execute('SELECT count(*) FROM improvement_experiment_trial_links WHERE trial_id IN (?,?)', actual).fetchone()[0], 0)
            recipe = dict(connection.execute('SELECT * FROM improvement_recipes WHERE id=?', (saved['recipe_id'],)).fetchone())
            link = dict(connection.execute("SELECT * FROM improvement_view_trial_links WHERE variant='candidate'").fetchone())
            pin = next(ref for ref in manifest['trial_refs'] if ref['trial_id'] == link['trial_id'])
        # Exercise the new normalized SQL boundary independently of the host
        # reader, against negative-only corruption of an actual owned link.
        for field, value in (('binding_hash', '0'*64), ('view_hash', '0'*64), ('cell_position', 3999), ('request_hash', '0'*64)):
            try:
                self.corrupt_stored('improvement_view_trial_links', field, value, link['trial_id'])
                row = {**recipe, 'id': 'ir_sql_bad_' + field, 'manifest_hash': 'f'*64, 'manifest_blob_hash': 'f'*64}
                with self.subTest(sql_guard=field):
                    self.assert_sql_refusal(row, pin)
            finally:
                self.corrupt_stored('improvement_view_trial_links', field, link[field], link['trial_id'])
        with closing(self.assets.store._conn()) as connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM improvement_recipes').fetchone()[0], 1)
            trial = dict(connection.execute('SELECT * FROM improvement_trials WHERE id=?', (link['trial_id'],)).fetchone())
        original = json.loads(trial['request_json'])
        # Even a forensic request/link hash pair cannot relabel the actual
        # frozen v4 experiment bundle/contract/case-set pins at this SQL boundary.
        for field in ('base_bundle_hash', 'candidate_bundle_hash', 'contract_hash', 'case_set_hash'):
            changed = copy.deepcopy(original)
            changed['pins'][field] = '0'*64
            digest = IM._hash(changed)
            try:
                self.corrupt_stored('improvement_trials', 'request_json', IM._json(changed), trial['id'], 'id')
                self.corrupt_stored('improvement_trials', 'request_hash', digest, trial['id'], 'id')
                self.corrupt_stored('improvement_view_trial_links', 'request_hash', digest, trial['id'])
                row = {**recipe, 'id': 'ir_sql_bad_' + field, 'manifest_hash': 'f'*64, 'manifest_blob_hash': 'f'*64}
                with self.subTest(sql_request_pin=field):
                    self.assert_sql_refusal(row, pin)
            finally:
                self.corrupt_stored('improvement_trials', 'request_json', trial['request_json'], trial['id'], 'id')
                self.corrupt_stored('improvement_trials', 'request_hash', trial['request_hash'], trial['id'], 'id')
                self.corrupt_stored('improvement_view_trial_links', 'request_hash', link['request_hash'], trial['id'])
        with closing(self.assets.store._conn()) as connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM improvement_recipes').fetchone()[0], 1)

    async def test_exact_historical_nine_still_refuses_actual_view_refs_atomically(self):
        import improvement_recipe_schema as nine
        archive, actual, generation = await self.completed_views()
        # Historical schema fixture only: owned view/result rows remain exact.
        with self.assets.store._Tx(self.assets.store) as connection:
            connection.execute('DROP TRIGGER improvement_recipe_trial_scope')
            connection.execute(next(sql for sql in nine.statements() if sql.startswith('CREATE TRIGGER improvement_recipe_trial_scope ')))
            connection.execute('UPDATE improvement_schema SET version=9')
            nine.assert_installed(connection)
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'recipe_trial_scope_mismatch'):
            self.capture_view(archive, generation, 'archive-view-historical-nine')
        with closing(self.assets.store._conn()) as connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM improvement_recipes').fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT count(*) FROM improvement_events WHERE operation='recipe_capture'").fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
