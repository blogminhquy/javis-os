"""A revocation, a late trace or a changed view asset during the archive write is refused."""
from _paths import ROOT, SERVER  # noqa: F401

import json
import time
import unittest
from contextlib import closing
from unittest.mock import patch

import improvement_store as IM
from improvement_blobs import AssetUnavailable

import _recipe_view_fixture as fixture


class RecipeViewRaceTests(fixture.RecipeViewFixture):
    async def test_view_archive_current_revocation_and_late_trace_during_last_blob_write_refuse(self):
        from improvement_trial_evidence import _packet
        archive, actual, generation = await self.completed_views()
        trial = actual[-1]
        with closing(self.assets.store._conn()) as connection:
            sequence = connection.execute('SELECT max(sequence)+1 FROM improvement_trial_observations WHERE trial_id=?', (trial,)).fetchone()[0]
        _, raw = _packet({'version': 1, 'sequence': sequence, 'type': 'worker_error',
            'reason': 'late_view_storage_observation', 'error_type': 'SyntheticFixture'})
        digest = self.assets.blobs.write(self.owner.brain_id, raw)
        write, injected = self.assets.blobs.write, False
        def late(brain, raw):
            nonlocal injected
            saved = write(brain, raw)
            if json.loads(raw).get('kind') == 'recipe' and not injected:
                injected = True
                with self.assets.store._Tx(self.assets.store) as connection:
                    connection.execute('INSERT INTO improvement_trial_observations VALUES(?,?,1,?,?,?,?,1,?)',
                        (trial, brain, sequence, 'worker_error', digest, IM._json([digest]), time.time()))
            return saved
        with patch.object(self.assets.blobs, 'write', side_effect=late), self.assertRaises((IM.ConflictError, AssetUnavailable)):
            self.capture_view(archive, generation, 'archive-late-view-trace')
        self.assertTrue(injected)
        self.no_view_publication()
        self.host.revoke(self.owner, 'association-experiment', expected_generation=1, event_key='archive-revoked-current-view-source')
        with patch.object(self.assets.blobs, 'read', side_effect=AssertionError('Revoked current authority cannot decrypt')):
            with self.assertRaises((PermissionError, IM.ConflictError)):
                self.capture_view(archive, generation, 'archive-revoked-current-view')
        self.no_view_publication()

    async def test_last_source_callback_cannot_change_authenticated_view_asset_sql_before_publication(self):
        archive, actual, generation = await self.completed_views()
        with closing(self.assets.store._conn()) as connection:
            asset = dict(connection.execute("SELECT a.* FROM improvement_effective_view_assets a "
                "JOIN improvement_effective_views v ON v.id=a.view_id WHERE v.variant='candidate'").fetchone())
            trigger = connection.execute("SELECT sql FROM sqlite_master WHERE name='improvement_effective_view_assets_update'").fetchone()[0]
        author_guard, observe = archive.authoring._guard, self.host._snapshot_observe
        active, calls, injected = None, 0, False
        def remember(connection, *args):
            nonlocal active
            result = author_guard(connection, *args)
            active = connection
            return result
        def last_callback(*args):
            nonlocal calls, injected
            result = observe(*args)
            if active is not None:
                calls += 1
                if calls == 2:
                    # Negative-only corruption through the final callback's
                    # owned connection; every actual guard is restored before
                    # the archive's SQL-only publication fence runs.
                    active.execute('DROP TRIGGER improvement_effective_view_assets_update')
                    active.execute('UPDATE improvement_effective_view_assets SET authority_hash=? WHERE view_id=?', ('0'*64, asset['view_id']))
                    active.execute(trigger)
                    injected = True
            return result
        with patch.object(archive.authoring, '_guard', side_effect=remember), \
             patch.object(self.host, '_snapshot_observe', side_effect=last_callback), \
             self.assertRaisesRegex(IM.ConflictError, 'recipe_authority_changed'):
            self.capture_view(archive, generation, 'archive-last-callback-view-asset')
        self.assertTrue(injected)
        self.no_view_publication()
        with closing(self.assets.store._conn()) as connection:
            self.assertEqual(connection.execute('SELECT authority_hash FROM improvement_effective_view_assets WHERE view_id=?',
                (asset['view_id'],)).fetchone()[0], asset['authority_hash'])


if __name__ == '__main__':
    unittest.main()
