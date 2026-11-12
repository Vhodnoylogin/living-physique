"""Offline transport and real native/WASM oracle checks; never launch Skyrim."""
import math
import copy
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
from live_modes.protocol import enum_is, queued_result, gfx_integer, mcm_ready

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
    def test_gfx_finite_integral_numbers_and_rejected_coercions(self):
        for value in (0,0.,1,1.,127,127.):
            self.assertEqual(gfx_integer(value,0,127,'modIndex'),int(value))
        for value in (None,True,False,-1,128,1.5,math.nan,math.inf,-math.inf,'1',{},[],1<<2048):
            with self.subTest(value=value),self.assertRaises(ValueError):gfx_integer(value,0,127,'modIndex')
        for value in (0.5,None,False,256.):
            with self.subTest(flags=value),self.assertRaises(ValueError):gfx_integer(value,0,255,'flags')
        self.assertEqual(gfx_integer(5.,0,255,'optionType'),5)
        self.assertEqual(gfx_integer(0.,0,7,'_state'),0)
        self.assertEqual([gfx_integer(x,0,2,'itemIndex') for x in (0.,1.,2.)],[0,1,2])

    def test_installed_mcm_state_enum_busy_is_not_ready_or_a_bitmask(self):
        self.assertTrue(mcm_ready(0));self.assertTrue(mcm_ready(0.))
        for state in range(1,9):
            self.assertFalse(mcm_ready(state));self.assertFalse(mcm_ready(float(state)))
        for state in (None,False,True,-1,9,16,255,8.5,math.nan,math.inf,-math.inf,'8',{},[],1<<2048):
            with self.subTest(state=state),self.assertRaises(ValueError):mcm_ready(state)
        # A valid but persistent DIALOG does not extend the existing poll bound.
        Batch=batch_type();batch=Batch.__new__(Batch);batch.end=100.
        with patch('time.monotonic',side_effect=[0.,0.,6.]),patch('time.sleep',return_value=None):
            with self.assertRaises(TimeoutError):batch.poll(lambda:8.,mcm_ready,5,'MCM ready')

    def test_actual_controller_waits_for_ready_after_retained_dialog_state(self):
        Batch=batch_type();batch=Batch.__new__(Batch);batch.end=time.monotonic()+25
        batch.journal=False;events=[];states=iter((0.,0.,8.,0.,0.,0.));selected=0;option_flags=0.
        choices=['Fitness only','Fitness + Living Physique nutrition','Fitness + Bethesda Survival hunger']
        actual_mod={'align':'right','clipIndex':0.,'enabled':True,'itemIndex':0.,
            'modIndex':1.,'modName':'Living Physique','text':'Living Physique'}
        def tool(label,name,args,write=False):
            nonlocal selected
            if name=='gfx' and args['op']=='get':
                path=args['path']
                if path.endswith('._state'):
                    value=next(states);events.append(('state',value));return {'ok':True,'value':value}
                if 'modListFader.list.entryList' in path:return {'ok':True,'value':[actual_mod]}
                if 'subListFader.list.entryList' in path:return {'ok':True,'value':[{'pageName':'General','pageIndex':0.}]}
                if 'optionsList.entryList' in path:
                    return {'ok':True,'value':[{'text':'Mode','optionType':5.,'flags':option_flags,'strValue':choices[selected]}]}
                if 'dialog.menuList.entryList' in path:
                    return {'ok':True,'value':[{'text':text,'itemIndex':float(i)} for i,text in enumerate(choices)]}
                raise AssertionError(path)
            events.append(('write',copy.deepcopy(args)))
            if name=='gfx' and args['op']=='batch':
                for op in args['ops']:
                    if op['path'].endswith('dialog.setActiveMenuIndex'):selected=op['args'][0]
            return {'ok':True}
        batch.tool=tool;batch.journal_open=lambda:True
        batch.pap=lambda *args,**kwargs:selected
        batch.close_journal=lambda:events.append(('closed',None))
        with patch('time.sleep',return_value=None):batch._mcm()
        busy=events.index(('state',8.));self.assertEqual(events[busy+1],('state',0.))
        accepted=[op['args'][0] for kind,args in events if kind=='write' and args.get('op')=='batch'
            for op in args['ops'] if op['path'].endswith('dialog.setActiveMenuIndex')]
        self.assertEqual(accepted,[0,1,2,1]);self.assertEqual(events[-1][0],'closed')
        for option_flags in (1.,2.,3.):
            events.clear();states=iter((0.,0.));selected=0;batch.end=time.monotonic()+25
            with self.subTest(flags=option_flags),self.assertRaisesRegex(ValueError,'disabled or hidden'):
                batch._mcm()
            self.assertFalse(any(op['path'].endswith('.selectOption')
                for kind,args in events if kind=='write' and args.get('op')=='batch' for op in args['ops']))

    def test_actual_retained_gfx_mod_row_reaches_next_controller_step(self):
        # Exact observed LP row from12J20261113-002110-1638e1; this is a
        # controller boundary fixture, not simulated UI/game acceptance.
        actual={'align':'right','clipIndex':0.0,'enabled':True,'itemIndex':0.0,
            'modIndex':1.0,'modName':'Living Physique','text':'Living Physique'}
        class NextUIRead(Exception):pass
        Batch=batch_type()
        def make(row):
            b=Batch.__new__(Batch);b.end=time.monotonic()+30;b.journal=False
            calls=[]
            def tool(label,name,args,write=False):
                calls.append((label,name,copy.deepcopy(args),write))
                if name=='menu':return {'ok':True}
                if name=='gfx' and args.get('op')=='get':
                    if 'modListFader.list.entryList' in args['path']:return {'ok':True,'value':[row]}
                    raise NextUIRead(args['path'])
                return {'ok':True}
            b.tool=tool;b.journal_open=lambda:True
            return b,calls
        raw=copy.deepcopy(actual);b,calls=make(raw)
        with self.assertRaises(NextUIRead):b._mcm()
        self.assertEqual(raw,actual)
        mod_select=[args for _,name,args,_ in calls if name=='gfx' and args.get('op')=='batch']
        self.assertEqual(len(mod_select),1)
        self.assertEqual(mod_select[0]['ops'][1]['args'],[actual])
        self.assertTrue(any('subListFader.list.entryList' in args.get('path','') for _,_,args,_ in calls))
        for value in (None,True,1.25,math.nan,math.inf,-1.,128.):
            row={**actual,'modIndex':value}
            b,calls=make(row)
            with self.subTest(modIndex=value),self.assertRaises(ValueError):b._mcm()
            self.assertFalse(any(name=='gfx' and args.get('op')!='get' for _,name,args,_ in calls))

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
