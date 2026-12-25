import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from app import Window


class MarkerTests(unittest.TestCase):
    def report(self, found, known, revision=12):
        ui = SimpleNamespace(map_open=True, marker_file=Mock(), revision=12,
                             previous=None, started=time.monotonic(), current_site=88,
                             sites={88:dict(site='Daisies'), 89:dict(site='Lavender'),
                                    90:dict(site='Lavender Cluster')},
                             site_picker=Mock(), node_label=Mock(), detail=Mock(),
                             show_node=Mock())
        ui.marker_file.read_text.return_value=json.dumps(
            dict(Revision=revision, Region=12, known=known, found=found))
        Window.read_markers(ui)
        return ui

    def test_excludes_unconfirmed_and_empty_sites(self):
        ui=self.report([88],[88,89])
        ui.site_picker.addItem.assert_called_once_with('Daisies',ui.sites[88])
        ui.site_picker.setVisible.assert_called_once_with(False)

    def test_empty_default_switches_to_confirmed(self):
        ui=self.report([89],[88,89])
        ui.show_node.assert_called_once_with(ui.sites[89])

    def test_no_mapped_targets(self):
        ui=self.report([],list(range(88,91)))
        ui.site_picker.addItem.assert_not_called()
        ui.node_label.setText.assert_called_once_with('No mapped sources in R12')

    def test_stale_result_ignored(self):
        ui=self.report([89],[88,89],revision=11)
        ui.show_node.assert_not_called()
        ui.site_picker.addItem.assert_not_called()
