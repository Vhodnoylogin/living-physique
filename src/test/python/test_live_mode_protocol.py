"""Offline transport and real native/WASM oracle checks; never launch Skyrim."""
import math
import importlib.util
import time
from types import ModuleType
from unittest.mock import patch
import os
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).parent))
from live_modes import projection_oracle as oracle
from live_modes.protocol import enum_is, queued_result

def batch_type():
    # Isolated controller unit test: native/runner are never called. Do not replace
    # the normal module or claim a fake engine is game qualification.
    dependency=ModuleType('skyrim_autotest');dependency.native=object();dependency.runner=object()
    source=Path(__file__).parent/'live_modes/mode_batch.py'
    spec=importlib.util.spec_from_file_location('live_modes._controller_test',source)
    module=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{'skyrim_autotest':dependency}):spec.loader.exec_module(module)
    return module.Batch

class ProtocolTests(unittest.TestCase):
    def test_only_typed_enums_ignore_case(self):
        for raw in ('unavailable', 'Unavailable', 'UNAVAILABLE'):
            self.assertTrue(enum_is(raw, 'unavailable'))
        for raw in (None, False, 0, ['off'], {'value': 'off'}, 'standalone', ' unavailable'):
            self.assertFalse(enum_is(raw, 'unavailable'))
        self.assertTrue(enum_is('Off', 'off'))
        self.assertNotEqual('Fitness only', 'fitness only')

    def test_only_typed_nonadmission_can_retry(self):
        self.assertIs(queued_result(False), False)
        self.assertIs(queued_result(True), True)
        for raw in (None, 0, 1, 'false', {}, []):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):queued_result(raw)

    def test_activity_retries_known_false_and_latches_unknown(self):
        Batch=batch_type()
        def make(values):
            batch=Batch.__new__(Batch);batch.end=time.monotonic()+10
            batch.state={'unknownMutation':False};batch.save=lambda:None
            calls=[]
            def pap(*args,**kwargs):
                calls.append((args,kwargs));value=values[len(calls)-1]
                if isinstance(value,BaseException):raise value
                return value
            batch.pap=pap
            return batch,calls
        batch,calls=make([False,False,True])
        with patch('time.sleep',return_value=None):self.assertIs(batch.submit_activity('test','smithing',1.),True)
        self.assertEqual(len(calls),3);self.assertFalse(batch.state['unknownMutation'])
        for value in (None,0,{},TimeoutError('unknown transport completion')):
            with self.subTest(value=value):
                batch,calls=make([value])
                with self.assertRaises((ValueError,TimeoutError)):batch.submit_activity('test','smithing',1.)
                self.assertTrue(batch.state['unknownMutation']);self.assertEqual(len(calls),1)
                with self.assertRaises(ValueError):batch.submit_activity('again','smithing',1.)
                self.assertEqual(len(calls),1)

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
