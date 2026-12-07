"""The classic panel host: one boot map drives the dock, and a data panel renders without page code."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from node_runner import run_node

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(shutil.which('node') is None, reason='node not on PATH'),
]

ROOT = Path(__file__).resolve().parents[3]
HARNESS = ROOT / 'tests' / 'frontend' / 'harness_panel_host.mjs'


@pytest.fixture(scope='module')
def results():
    proc = run_node(str(HARNESS))
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout)


def test_a_page_backed_panel_still_uses_its_own_toggle(results):
    assert results['pageBacked'] is True


def test_a_data_panel_is_built_by_the_host_and_calls_its_operation(results):
    assert results['genericOpened'] is True
    assert results['operationCalled'] is True
    assert results['genericRows'] == 3, 'a header row and the two answer rows'


def test_the_docks_menu_is_the_boot_map(results):
    """A data panel gets a generated status-bar button; a page-backed panel does not; a disabled
    entry's button is hidden. A second list of panel ids never enters the page."""
    assert results['menuButton'] == 'Acme notes'
    assert results['menuVisible'] is True
    assert results['menuHidden'] is True
    assert results['noDuplicate'] is True


def test_opening_another_dock_closes_and_clears_the_previous_one(results):
    assert results['closed'] is True
    assert results['closedHeight'] == '', 'an inline height would beat the CSS that hides the dock'


def test_pressing_the_same_panel_again_closes_it(results):
    assert results['toggledOff'] is True


def test_the_generic_panel_speaks_through_the_catalogue(results):
    """A panel built at runtime carries the i18n key, so a language switch repaints it too."""
    assert results['closeKey'] == 'stats.close'
    assert results['noOperationKey'] == 'panel.schema.noOperation'


def test_a_page_backed_panel_follows_the_map_both_ways(results):
    """A hidden entry hides the page's own button; enabling it again shows that button again."""
    assert results['triggerShown'] is True
    assert results['triggerHidden'] is True
    assert results['triggerShownAgain'] is True


def test_a_disabled_or_removed_data_panel_leaves_the_dock(results):
    """A switched-off panel closes and comes back; an uninstalled one takes its button and dock."""
    assert results['disabledClosed'] is True
    assert results['disabledButton'] is True
    assert results['reenabledButton'] is True
    assert results['removedClosed'] is True
    assert results['removedButton'] is True


def test_the_generic_panel_is_not_a_second_renderer_table():
    """The boot map names a data panel; the host has no entry for its id in RENDERERS."""
    source = (ROOT / 'backend' / 'static' / 'js' / 'panel-host.js').read_text(encoding='utf-8')
    table = source.split('var RENDERERS = {', 1)[1].split('};', 1)[0]
    assert 'acme_notes' not in table
    assert 'renderGeneric' in source
