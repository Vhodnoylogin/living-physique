"""Offline transport and real native/WASM oracle checks; never launch Skyrim."""
import math
import os
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).parent))
from live_modes import projection_oracle as oracle
from live_modes.protocol import enum_is

class ProtocolTests(unittest.TestCase):
    def test_only_typed_enums_ignore_case(self):
        for raw in ('unavailable', 'Unavailable', 'UNAVAILABLE'):
            self.assertTrue(enum_is(raw, 'unavailable'))
        for raw in (None, False, 0, ['off'], {'value': 'off'}, 'standalone', ' unavailable'):
            self.assertFalse(enum_is(raw, 'unavailable'))
        self.assertTrue(enum_is('Off', 'off'))
        self.assertNotEqual('Fitness only', 'fitness only')

    def test_fixture_rejects_unobserved_or_invalid_getter_values(self):
        root=Path('unused-inputs')
        for values, reserve, day in (([0]*5,0,0),([0]*6,math.nan,0),([0]*6,0,math.inf),
                                    ([True]*6,0,0),([0.1]*6,0,0),([0]*6,2,0),([0]*6,0,0.1)):
            with self.subTest(values=values, reserve=reserve, day=day):
                with self.assertRaises(ValueError):
                    oracle.projection_fixture(root, values, reserve, day, {})

    @unittest.skipUnless(os.environ.get('LP_MODE_PACKET_ROOT'), 'explicit pinned native/WASM packet required')
    def test_actual_native_wasm_signed_projection(self):
        root=Path(os.environ['LP_MODE_PACKET_ROOT'])
        for condition in (.25, -.25):
            with self.subTest(condition=condition):
                result=oracle.evaluate(root,[condition]*6,.25,1.,1)
                self.assertIn('wasm',result)
                self.assertEqual(result['native']['morphs'],result['wasm']['morphs'])
                self.assertNotEqual(result['native']['morphs']['ArmsBiceps'],
                                    result['linearControl']['morphs']['ArmsBiceps'])
                self.assertFalse(result['internalConditionBitExactClaim'])
if __name__=='__main__':unittest.main()
