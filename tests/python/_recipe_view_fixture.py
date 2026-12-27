"""Shared fixture of the test_improvement_recipe_view_*.py files: an owned service with two completed view trials.

Building it takes most of the time of each test, so the five tests that need it sit in three files that CI can run at the
same time (2026-12-27). In one file they took 220 to 390 s and held a whole CI run back.
"""
from _paths import ROOT, SERVER  # noqa: F401

import json
import sqlite3
import time
import unittest
from contextlib import closing
from unittest.mock import patch

from test_improvement_recipe_archive import semantic_capture

import test_improvement_host_snapshots as sources
import test_improvement_view_sources as view_sources
import test_improvement_view_execution as view_execution


class RecipeViewFixture(view_sources.SourceFixture, unittest.IsolatedAsyncioTestCase):
    owned_service = view_execution.ViewExecutionTests.owned_service
    admit = view_execution.ViewExecutionTests.admit
    view_adapter_factory = view_execution.ViewExecutionTests.view_adapter_factory

    def setUp(self):
        with patch.object(sources.HostSnapshotTests, 'context_capture', semantic_capture):
            view_sources.SourceFixture.setUp(self)

    async def completed_views(self):
        import improvement_claude as native
        from improvement_trial_runner import TrialRunner
        from improvement_comparison_results import ComparisonResults
        from improvement_recipe_archive import RecipeArchive
        service, _ = self.owned_service()
        self.trials, self.executed, self.closed, self.workspaces = service.trials, 0, 0, {}
        actual = []
        for position in (0, 1):
            with patch.object(native.ClaudeTrialAdapter, 'verify', return_value={'supported': True, 'capability_hash': 'd' * 64}):
                admitted = self.admit(service, key='archive-view-storage-cell-' + str(position))
            result = await TrialRunner(self.trials, context_loader=self.host.context_loader,
                live_guard=self.host.live_guard, adapter_factory=self.view_adapter_factory).run(self.owner, admitted.trial_id)
            self.assertEqual(result['status'], 'completed', result)
            actual.append(admitted.trial_id)
        reports = ComparisonResults(self.f.plans)
        reports.create(self.owner, self.comparison['id'], expected_generation=self.generation(), event_key='archive-view-storage-report')
        archive = RecipeArchive(self.f.plans)
        generation = self.generation()
        with closing(self.assets.store._conn()) as connection:
            captured = archive._capture(connection, self.owner, 'association-experiment', self.proposal['id'], generation, 1)
            self.assertTrue(set(actual) <= {ref['trial_id'] for ref in captured['refs']})
            self.assertTrue(all(json.loads(connection.execute('SELECT request_json FROM improvement_trials WHERE id=?',
                (trial,)).fetchone()[0])['version'] == 4 for trial in actual))
        return archive, actual, generation

    def capture_view(self, archive, generation, key, *, principal=None):
        return archive.capture(self.owner if principal is None else principal, 'association-experiment', self.proposal['id'],
            {'kind': 'procedure', 'cue': 'When checking view evidence', 'procedure': 'Check the controlling subtotal.',
             'applicability': [], 'exclusions': [], 'expires_at': time.time() + 4000000},
            expected_generation=generation, expected_context_generation=1, event_key=key)

    def no_view_publication(self):
        with closing(self.assets.store._conn()) as connection:
            for table in ('improvement_recipes', 'improvement_recipe_states', 'improvement_recipe_trial_refs'):
                self.assertEqual(connection.execute('SELECT count(*) FROM ' + table).fetchone()[0], 0, table)
            self.assertEqual(connection.execute("SELECT count(*) FROM improvement_events WHERE operation='recipe_capture'").fetchone()[0], 0)

    def corrupt_stored(self, table, column, value, identifier, key='trial_id'):
        # Negative-only forensic corruption: ordinary writers cannot create
        # this state. Restore every exact SQL guard before the public reader.
        with self.assets.store._Tx(self.assets.store) as connection:
            triggers = list(connection.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?", (table,)))
            for trigger in triggers:
                connection.execute('DROP TRIGGER ' + trigger['name'])
            connection.execute('UPDATE '+table+' SET '+column+'=? WHERE '+key+'=?', (value, identifier))
            for trigger in triggers:
                connection.execute(trigger['sql'])

    def assert_sql_refusal(self, row, pin):
        with closing(self.assets.store._conn()) as connection:
            connection.execute('BEGIN IMMEDIATE')
            try:
                with self.assertRaisesRegex(sqlite3.IntegrityError, 'recipe_trial_scope_mismatch'):
                    connection.execute('INSERT INTO improvement_recipes('+','.join(row)+') VALUES('+','.join('?' for _ in row)+')', list(row.values()))
                    connection.execute('INSERT INTO improvement_recipe_trial_refs VALUES(?,?,?,?,?,?,?,?,?)',
                        (row['id'], self.owner.brain_id, 0, pin['trial_id'], pin['attempt'], pin['result_id'],
                         pin['result_hash'], pin['trace_hash'], pin['trace_count']))
            finally:
                connection.rollback()
