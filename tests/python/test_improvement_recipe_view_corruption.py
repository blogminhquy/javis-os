"""A stored view, binding, result, cell or request that was altered is refused by the recipe archive."""
from _paths import ROOT, SERVER  # noqa: F401

import copy
import json
import unittest
from contextlib import closing
from unittest.mock import patch

import improvement_store as IM
from improvement_blobs import AssetUnavailable

import _recipe_view_fixture as fixture


class RecipeViewCorruptionTests(fixture.RecipeViewFixture):
    async def test_actual_archive_refuses_stored_view_comparison_binding_source_result_cell_and_request_drift(self):
        archive, actual, generation = await self.completed_views()
        with closing(self.assets.store._conn()) as connection:
            link = dict(connection.execute("SELECT * FROM improvement_view_trial_links WHERE variant='candidate'").fetchone())
            trial = dict(connection.execute('SELECT * FROM improvement_trials WHERE id=?', (link['trial_id'],)).fetchone())
            baseline = connection.execute("SELECT id FROM improvement_effective_views WHERE variant='baseline'").fetchone()[0]
            asset = dict(connection.execute('SELECT * FROM improvement_effective_view_assets WHERE view_id=?', (link['view_id'],)).fetchone())
            result = dict(connection.execute('SELECT * FROM improvement_trial_results WHERE trial_id=?', (link['trial_id'],)).fetchone())
        request = json.loads(trial['request_json'])
        foreign_comparison = copy.deepcopy(request)
        foreign_comparison['lineage']['comparison_id'] = 'foreign-comparison'
        mutations = [
            ('improvement_view_trial_links', 'view_id', baseline, link['view_id'], link['trial_id'], 'trial_id'),
            ('improvement_view_trial_links', 'binding_hash', '0'*64, link['binding_hash'], link['trial_id'], 'trial_id'),
            ('improvement_view_trial_links', 'cell_position', 3999, link['cell_position'], link['trial_id'], 'trial_id'),
            ('improvement_effective_view_assets', 'authority_hash', '0'*64, asset['authority_hash'], link['view_id'], 'view_id'),
            ('improvement_trial_results', 'result_hash', '0'*64, result['result_hash'], result['id'], 'id'),
            ('improvement_trials', 'request_json', IM._json(foreign_comparison), trial['request_json'], trial['id'], 'id'),
            ('improvement_trials', 'request_hash', '0'*64, trial['request_hash'], trial['id'], 'id'),
        ]
        for table, column, damaged, original, identifier, key in mutations:
            with self.subTest(table=table, column=column):
                try:
                    self.corrupt_stored(table, column, damaged, identifier, key)
                    if column == 'request_json':
                        self.corrupt_stored('improvement_trials', 'request_hash', IM._hash(foreign_comparison), trial['id'], 'id')
                    with self.assertRaises((PermissionError, IM.ConflictError, AssetUnavailable, ValueError)):
                        self.capture_view(archive, generation, 'archive-corrupt-view-' + column)
                    self.no_view_publication()
                finally:
                    self.corrupt_stored(table, column, original, identifier, key)
                    if column == 'request_json':
                        self.corrupt_stored('improvement_trials', 'request_hash', trial['request_hash'], trial['id'], 'id')
        from resonance_store import Principal
        with patch.object(self.assets.blobs, 'read', side_effect=AssertionError('Foreign brain cannot decrypt archive evidence')):
            with self.assertRaises(PermissionError):
                self.capture_view(archive, generation, 'archive-foreign-view-brain', principal=Principal('owner', 'foreign-owner', 'foreign-brain'))
        self.no_view_publication()
        # The exact valid graph remains readable after each corruption control.
        saved = self.capture_view(archive, generation, 'archive-restored-view-graph')
        self.assertEqual(saved['kind'], 'recorded')


if __name__ == '__main__':
    unittest.main()
