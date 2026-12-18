"""Exercise the reporting layer using in-memory paper observations only."""
import unittest
from copy import deepcopy
from datetime import datetime, timezone
from unittest.mock import patch

import analytics
import frozen_forward as frozen
import paper
import recovered_forward as recovered


JAN1 = int(datetime(2027, 1, 1, tzinfo=timezone.utc).timestamp())
DEC31 = JAN1 - paper.DAY
BEAR = dict(core=False, arm=False, cycle=False, bear=True)


class ExitPlanTests(unittest.TestCase):
    def test_calendar_and_delayed_exit(self):
        state = paper.new_state()
        targets = dict(core=-.25, wco=-.25, short=-.25, hold=1., arm=0., cycle=0., cash=0.)
        paper.observe(state, DEC31, 100., 100., targets)
        paper.observe(state, DEC31 + 13*3600, 100., 100., targets)  # ETX entry
        before = deepcopy(state)
        report = analytics.build({'core': state})
        self.assertEqual(before, state)
        self.assertFalse(report['closed_trades'])
        plans = {a['account']: a['exit_plan'] for a in report['accounts']}
        for name in ('CA-LS25-R10', 'Short25-calendar', 'WCO-7-price-challenger', 'ETX-1-quote-challenger'):
            self.assertEqual(plans[name]['kind'], 'calendar')
            self.assertEqual(plans[name]['review_ts'], JAN1)
        self.assertEqual(plans['BTC-buy-hold']['kind'], 'no_exit')
        self.assertIsNone(plans['BTC-buy-hold']['review_ts'])
        self.assertEqual(plans['Cash']['kind'], 'cash')

        observed = JAN1 + 900
        targets.update(core=0., wco=0., short=0.)
        paper.observe(state, observed, 100., 100., targets)
        a, fills, closed = analytics.attribute(state, 'CA-LS25-R10', 'core')
        self.assertEqual(a['exit_plan']['kind'], 'cash')
        self.assertEqual([f['position_effect'] for f in fills], ['open', 'close'])
        self.assertEqual(closed[0]['exit_ts'], observed)
        self.assertEqual(closed[0]['held_seconds'], observed - DEC31)
        self.assertEqual(closed[0]['exit_reason'], 'target_change')
        self.assertEqual(closed[0]['exit_price'], 100.)

        etx = 'ETX-1-quote-challenger'
        a, _, closed = analytics.attribute(state, etx, 'core')
        self.assertFalse(closed)
        self.assertEqual(a['exit_plan']['kind'], 'pending')
        self.assertEqual(a['exit_plan']['review_ts'], observed + paper.DAY)
        paper.observe(state, observed + paper.DAY + 60, 100., 100., targets)
        a, _, closed = analytics.attribute(state, etx, 'core')
        self.assertTrue(a['reconciled'])
        self.assertEqual(closed[0]['exit_reason'], 'deadline_market')

    def test_rebalance_then_reversal(self):
        state = recovered.new()
        name = 'UDS-LS25-Recovered-v1-40bp'
        recovered.apply(state, DEC31, 100., 100., BEAR)
        recovered.apply(state, DEC31 + 3600, 140., 140., BEAR)
        a, fills, closed = analytics.attribute(state, name, 'recovered')
        self.assertEqual(fills[-1]['position_effect'], 'reduce')
        self.assertFalse(closed)
        self.assertEqual(a['open_episode']['held_seconds'], 3600)
        self.assertEqual(a['exit_plan']['review_ts'], JAN1)
        recovered.apply(state, DEC31 + 7200, 100., 100., BEAR)
        recovered.apply(state, JAN1, 140., 140., dict(BEAR, bear=False, core=True, cycle=True))
        a, fills, closed = analytics.attribute(state, name, 'recovered')
        self.assertTrue(a['reconciled'])
        self.assertEqual([f['position_effect'] for f in fills], ['open', 'reduce', 'add', 'reverse'])
        self.assertEqual([trade['direction'] for trade in closed], ['short'])
        self.assertEqual(closed[0]['held_seconds'], paper.DAY)
        self.assertEqual(a['open_episode']['direction'], 'long')
        self.assertEqual(a['open_episode']['entry_ts'], JAN1)

    def test_ofac_uses_signal_clock_and_renewal_keeps_single_episode(self):
        state = recovered.new()
        name = 'OFAC-7-Recovered-v1-40bp'
        start = DEC31 - 14*paper.DAY
        for week in (0, 1, 2):
            observed = start + week*7*paper.DAY
            with patch.object(recovered.time, 'time', return_value=observed), \
                 patch.object(frozen, 'futures_signal', return_value={'active': False}), \
                 patch.object(recovered, 'fetch_flow', return_value=({'active': week < 2}, [])):
                recovered.collect(state, observed)
            recovered.apply(state, observed + 10, 100., 100., BEAR)
            a, fills, closed = analytics.attribute(state, name, 'recovered')
            if week < 2:
                self.assertEqual(a['exit_plan']['kind'], 'hold')
                self.assertEqual(a['exit_plan']['review_ts'], observed + 7*paper.DAY)
                self.assertEqual(a['open_episode']['entry_ts'], start + 10)
                self.assertEqual(len(fills), 1)
                self.assertFalse(closed)
        self.assertEqual(a['exit_plan']['kind'], 'cash')
        self.assertEqual(len(closed), 1)
        self.assertEqual(closed[0]['held_seconds'], 14*paper.DAY)
        self.assertEqual(closed[0]['exit_ts'], DEC31 + 10)

    def test_halving_and_buy_hold_have_no_fixed_exit(self):
        state = frozen.new()
        with patch.object(frozen, 'snapshot', return_value={'for_day': JAN1, 'observed_utc': DEC31}), \
             patch.object(frozen, 'futures_signal', return_value={'active': False}):
            frozen.observe(state, DEC31 + 60, 100., 100., [[DEC31 - paper.DAY, 100, 100, 100, 100, 1]], now=DEC31 + 60)
        for name, kind in [('BACM-halving', 'signal'), ('BACM-buy-hold', 'no_exit')]:
            a, _, _ = analytics.attribute(state, name, 'frozen')
            self.assertEqual(a['position'], 'long')
            self.assertEqual(a['exit_plan']['kind'], kind)
            self.assertIsNone(a['exit_plan']['review_ts'])
