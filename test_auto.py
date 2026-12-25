import unittest
from unittest.mock import patch,Mock
from concurrent.futures import Future
from types import SimpleNamespace
from app import Window,stock_snapshot


class AutoStockTests(unittest.TestCase):
    @patch('app.api',return_value={'buildings':[]})
    @patch('app.personal_stock')
    def test_no_player(self,personal,api):
        self.assertEqual(stock_snapshot('12',''),({'buildings':[]},{}))
        personal.assert_not_called()

    @patch('app.api',return_value={'buildings':[]})
    @patch('app.personal_stock',return_value=({},['Bags']))
    def test_partial_failure(self,personal,api):
        with self.assertRaises(ValueError):stock_snapshot('12','42')

    def test_inflight_check_blocks_second_request(self):
        ui=SimpleNamespace(raw=True,timer=Mock(),stock_job=Future())
        ui.timer.isActive.return_value=False
        Window.auto_stock(ui)
        self.assertFalse(ui.stock_job.done())

    @patch('app.QApplication')
    def test_failed_check_keeps_last_counts(self,qt):
        from PySide6.QtCore import Qt
        qt.activePopupWidget.return_value=None
        qt.mouseButtons.return_value=Qt.NoButton
        job=Future()
        job.set_exception(TimeoutError())
        ui=SimpleNamespace(stock_job=job,stock_poll=Mock(),stock_epoch=1,stock_epoch_at_start=1,
                           timer=Mock(),raw=({},[],{}),sources={'Bags':[1]},failed=[],stock_status=Mock())
        ui.timer.isActive.return_value=False
        Window.finish_stock(ui)
        self.assertEqual(ui.sources,{'Bags':[1]})
        ui.stock_status.assert_called_once()
        self.assertIsNone(ui.stock_job)
