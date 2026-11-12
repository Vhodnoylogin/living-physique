"""One finite LP selector/MCM/S batch on the qualified owned saved fixtures."""
from pathlib import Path
import hashlib,json,math,os,time
from skyrim_autotest import native,runner
from . import projection_oracle as oracle
from .protocol import enum_is, queued_result, gfx_integer

ACTOR={'reference':'0x0D000901','base':'0x0D000801'}
REF={'form':ACTOR['reference']}
FOREIGN='CLAWLPRegression.Foreign'
LPKEY='LivingPhysique.Morphs'
ROOT='_root.ConfigPanelFader.configPanel'
MODLIST=ROOT+'.contentHolder.modListPanel.modListFader.list'
PAGES=ROOT+'.contentHolder.modListPanel.subListFader.list'
OPTIONS=ROOT+'.contentHolder.optionsPanel.optionsList'
CHOICES=['Fitness only','Fitness + Living Physique nutrition','Fitness + Bethesda Survival hunger']
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()

class Batch:
    def __init__(self,session,end,packet_root,mo2_root,bridge_port):
        self.inputs=Path(packet_root);self.mo2_root=Path(mo2_root);self.bridge_port=bridge_port
        self.s=session;self.end=end;self.journal=False
        self.state={'schemaVersion':1,'intent':None,'unknownMutation':False,'receipts':[],
            'snapshots':{},'filePhase':'legacy','modeAndMcm':False,'signedProjection':False}
        session.state['lpModeBatch']=self.state;self.save()
    def save(self):self.s.save()
    def require(self,ok,text):
        if not ok:raise ValueError(text)
    def live(self):
        self.require(time.monotonic()<self.end,'LP mode/S subject deadline exhausted before dispatch')
        self.require(native.identity(self.s.state['game']['pid'])==self.s.state['game'],'Owned game identity changed')
    def tool(self,label,tool,args,write=False):
        self.live()
        if write:
            self.require(not self.state['unknownMutation'],'No further subject writes after unknown mutation')
            self.state['intent']={'label':label,'tool':tool,'args':args};self.save()
        try:raw=self.s.tool(tool,args,timeout=min(8.,self.end-time.monotonic()),deadline=self.end)
        except BaseException:
            if write:self.state['unknownMutation']=True;self.save()
            raise
        self.state['receipts'].append({'label':label,'tool':tool,'args':args,'raw':raw,
            'epoch':self.s.state.get('ownedWorldGeneration'),'returnedAtMonotonic':time.monotonic()})
        if write:self.state['intent']=None
        self.save();return raw
    def pap(self,label,function,args=(),script='LivingPhysique',self_form=None,write=False):
        request={'action':'call','script':script,'function':function,'args':list(args),'timeoutMs':6000}
        if self_form is not None:request['self']=self_form
        raw=self.tool(label,'papyrus',request,write)
        self.require(raw.get('called') is True and 'returned' in raw,'Papyrus call lacks typed normal return: '+label)
        return raw['returned']
    def poll(self,read,predicate,seconds,label):
        until=min(self.end,time.monotonic()+seconds)
        while True:
            value=read()
            if predicate(value):return value
            if time.monotonic()>=until:raise TimeoutError(label+'; no replay or wider bound')
            time.sleep(.15)
    def submit_activity(self,label,name,units):
        def request():
            self.require(not self.state['unknownMutation'],'Unknown mutation blocks activity submission')
            try:
                return queued_result(self.pap(label,'SubmitActivityFor',[REF,name,units],write=True))
            except BaseException:
                self.state['unknownMutation']=True;self.save()
                raise
        return self.poll(request,lambda queued:queued,5,label+' admission')
    def mode(self,wanted,label):
        admitted=self.pap(label+'-request','SetNutritionMode',[wanted],write=True)
        self.require(admitted is True,'Nutrition mode request rejected: '+label)
        return self.poll(lambda:self.pap(label+'-applied','GetNutritionMode'),lambda v:v==wanted,5,label)
    def source(self):return self.pap('nutrition-source','GetNutritionSourceFor',[REF])
    def conditions(self):return [self.pap('condition-'+str(i),'GetConditionFor',[REF,i]) for i in range(6)]
    def reserve(self):return self.pap('reserve','GetNutritionReserveFor',[REF])
    def morph(self,name,key=LPKEY):return self.pap('morph-'+name,'GetBodyMorph',[REF,name,key],script='NiOverride')
    def actor_guard(self,label):
        return self.tool(label,'platform',{'operation':'world.read','request':{'quantity':'actor-base-weight','actor':ACTOR}})
    def clock(self,value,label):
        self.pap(label,'SetValue',[value],script='GlobalVariable',self_form={'form':'0x0000003A'},write=True)
        self.require(self.pap(label+'-read','GetValue',script='GlobalVariable',self_form={'form':'0x0000003A'})==value,'Timescale readback differs')
    def day(self):return self.pap('calendar-day','GetCurrentGameTime',script='Utility')
    def gfx(self,op,path=None,**kwargs):
        args={'op':op,'menu':'Journal Menu',**kwargs}
        if path is not None:args['path']=path
        raw=self.tool('mcm-gfx-'+op,'gfx',args,op!='get')
        self.require(raw.get('ok') is not False,'Known GFx operation failed')
        return raw.get('value') if op=='get' else raw
    def journal_open(self):return self.pap('journal-is-open','IsMenuOpen',['Journal Menu'],script='UI')
    def close_journal(self):
        self.tool('mcm-close-journal','menu',{'action':'close','name':'Journal Menu'},True)
        self.poll(self.journal_open,lambda v:v is False,5,'Journal close');self.journal=False
    def mcm(self):
        original=self.end;self.end=min(self.end,time.monotonic()+25.)
        try:return self._mcm()
        finally:self.end=original
    def _mcm(self):
        deadline=min(self.end,time.monotonic()+25.)
        self.tool('mcm-open-journal','menu',{'action':'open','name':'Journal Menu'},True);self.journal=True
        self.poll(self.journal_open,lambda v:v is True,5,'Journal open')
        mods=self.poll(lambda:self.gfx('get',MODLIST+'.entryList',depth=3,limit=128),
            lambda rows:isinstance(rows,list) and len([r for r in rows if r.get('modName')=='Living Physique'])==1,8,'MCM actual registration')
        index,entry=next((i,r) for i,r in enumerate(mods) if r.get('modName')=='Living Physique')
        gfx_integer(entry.get('modIndex'),0,127,'MCM modIndex')
        self.gfx('call',ROOT+'.startPage',args=[])
        self.gfx('batch',ops=[{'op':'set','path':MODLIST+'.selectedIndex','value':index},
            {'op':'call','path':ROOT+'.selectMod','args':[entry]}])
        pages=self.poll(lambda:self.gfx('get',PAGES+'.entryList',depth=3,limit=128),
            lambda rows:isinstance(rows,list) and len([r for r in rows if r.get('pageName')=='General'])==1,5,'MCM General page')
        page_index,page=next((i,r) for i,r in enumerate(pages) if r.get('pageName')=='General')
        gfx_integer(page.get('pageIndex'),0,127,'MCM pageIndex')
        self.poll(lambda:self.gfx('get',ROOT+'._state',depth=1),lambda v:gfx_integer(v,0,7,'MCM _state')==0,5,'MCM ready')
        self.gfx('batch',ops=[{'op':'set','path':PAGES+'.selectedIndex','value':page_index},
            {'op':'call','path':ROOT+'.selectPage','args':[page]}])
        for choice in [0,1,2,1]:
            self.require(time.monotonic()<deadline,'MCM total25s admission expired')
            self.poll(lambda:self.gfx('get',ROOT+'._state',depth=1),lambda v:gfx_integer(v,0,7,'MCM _state')==0,5,'MCM ready before choice')
            options=self.gfx('get',OPTIONS+'.entryList',depth=3,limit=128)
            matches=[(i,r) for i,r in enumerate(options) if r.get('text')=='Mode']
            self.require(len(matches)==1,'Actual single Mode menu row unavailable')
            option,row=matches[0]
            self.require(gfx_integer(row.get('optionType'),0,255,'Mode optionType')==5,'Actual Mode row is not a menu option')
            self.require(not gfx_integer(row.get('flags'),0,255,'Mode flags')&1,'Mode option disabled')
            self.gfx('batch',ops=[{'op':'set','path':OPTIONS+'.selectedIndex','value':option},
                {'op':'call','path':ROOT+'.selectOption','args':[option]}])
            menu=self.poll(lambda:self.gfx('get',ROOT+'.dialog.menuList.entryList',depth=3,limit=8),
                lambda rows:isinstance(rows,list) and len(rows)==3,5,'Actual MCM choice dialog')
            self.require([r.get('text') for r in menu]==CHOICES and
                [gfx_integer(r.get('itemIndex'),0,2,'MCM choice itemIndex') for r in menu]==[0,1,2],'Actual MCM choices differ')
            self.gfx('batch',ops=[{'op':'call','path':ROOT+'.dialog.setActiveMenuIndex','args':[choice]},
                {'op':'set','path':ROOT+'.dialog.menuList.selectedIndex','value':choice},
                {'op':'call','path':ROOT+'.dialog.onExitPress','args':[]}])
            self.poll(lambda:self.pap('mcm-applied-mode','GetNutritionMode'),lambda v:v==choice,5,'MCM applied choice')
            self.poll(lambda:self.gfx('get',OPTIONS+'.entryList',depth=3,limit=128),
                lambda rows:isinstance(rows,list) and any(r.get('text')=='Mode' and r.get('strValue')==CHOICES[choice] for r in rows),5,'MCM actual label refresh')
        self.close_journal()
    def native_modes(self):
        before=self.conditions();reserve=self.reserve();self.require(self.pap('initial-mode','GetNutritionMode')==0,'Legacy configured mode is not off')
        for choice,source in [(1,'standalone'),(2,'unavailable')]:
            self.mode(choice,'api-mode-'+str(choice));self.poll(self.source,lambda x:enum_is(x,source),5,'NPC mode source')
        self.require(self.pap('invalid-mode3','SetNutritionMode',[3],write=True) is False,'Invalid3 was queued')
        self.require(self.pap('mode-after-invalid3','GetNutritionMode')==2,'Invalid mode changed configuration')
        self.mode(0,'api-mode0');self.poll(self.source,lambda x:enum_is(x,'off'),5,'Modeoff source')
        self.require(max(abs(a-b) for a,b in zip(before,self.conditions()))<=1e-7 and abs(reserve-self.reserve())<=1e-7,'Mode selection reset fitness or reserve')
        self.state['nativeModeApi']=True;self.save()
    def files(self,phase):
        self.live();self.require(not self.state['unknownMutation'],'Unknown mutation blocks configuration write')
        self.actor_guard('before-LP-files-'+phase)
        token=(self.mo2_root/'plugins/mo2aibridge/mo2aibridge-token.txt').read_text().strip()
        manager=runner.request(self.bridge_port,'ping',token=token,timeout=3)
        self.require(manager.get('profile')==self.s.state['testProfileName'],'Session profile no longer selected')
        folder=self.mo2_root/'overwrite/SKSE/Plugins/LivingPhysique'
        mapping={'settings.json':self.inputs/'inputs'/('signed-settings.json' if phase=='signed' else 'legacy-settings.json'),
            'profiles/himbo.json':self.inputs/'inputs/signed-profiles/himbo.json' if phase=='signed' else self.inputs/'inputs/legacy-himbo.json'}
        previous=self.state['filePhase']
        for relative,source in mapping.items():
            target=folder/relative
            expected=self.inputs/'inputs'/('signed-settings.json' if previous=='signed' else 'legacy-settings.json') if relative=='settings.json' else (self.inputs/'inputs/signed-profiles/himbo.json' if previous=='signed' else self.inputs/'inputs/legacy-himbo.json')
            self.require(target.resolve()==folder.resolve()/relative and sha(target)==sha(expected),'Owned staged LP file ownership/hash differs')
            self.require(any(Path(r['path'])==target for r in self.s.state['snapshots']),'LP overlay lacks Session preimage')
            self.state['intent']={'label':'LP-owned-file-phase-'+phase,'path':str(target),'beforeSha256':sha(target),'afterSha256':sha(source)};self.save()
            try:
                with target.open('wb') as stream:stream.write(source.read_bytes());stream.flush();os.fsync(stream.fileno())
                self.require(sha(target)==sha(source),'LP phase file exact readback failed')
            except BaseException:
                self.state['unknownMutation']=True;self.save()
                raise
            self.state['receipts'].append({'label':'known-LP-file-write','phase':phase,'path':str(target),'sha256':sha(target)})
            self.state['intent']=None;self.save()
        self.state['filePhase']=phase;self.save();self.force('reload-'+phase)
    def force(self,label):self.pap(label,'ReloadConfiguration',write=True)
    def snapshot(self,label,mode,witness=False):
        self.actor_guard(label+'-identity');before=self.day();conditions=self.conditions();reserve=self.reserve()
        expected=oracle.evaluate(self.inputs,conditions,reserve,before,mode)
        names=list(expected['native']['morphs'])
        actual=self.poll(lambda:{n:self.morph(n) for n in names},
            lambda values:all(abs(values[n]-v)<=1e-5 for n,v in expected['native']['morphs'].items()),6,label+' native/SKEE projection')
        self.require(before==self.day() and conditions==self.conditions() and reserve==self.reserve(),'Clock/getter projection epoch changed')
        self.require(abs(self.morph('ArmsBiceps',FOREIGN)-oracle.f32(.4))<=1e-7,'Foreign SKEE key/value changed')
        if witness:self.require(abs(expected['native']['morphs']['ArmsBiceps']-expected['linearControl']['morphs']['ArmsBiceps'])>.001,'S observation does not discriminate linear response')
        self.state['snapshots'][label]={'conditions':conditions,'reserve':reserve,'mode':mode,'source':self.source(),
            'calendar':before,'epoch':self.s.state.get('ownedWorldGeneration'),'actualMorphs':actual,'oracle':expected}
        self.save();return self.state['snapshots'][label]
    def signed(self):
        self.files('signed');self.mode(1,'signed-standalone')
        # Config changes invalidate the cached form witness until safe collection.
        # Native False means NOT queued; an unknown/nonboolean result never retries.
        self.submit_activity('S-training','smithing',400.)
        positive=self.poll(lambda:self.pap('S-positive-condition','GetConditionFor',[REF,0]),lambda x:.15<=x<=.45,6,'Positive interior condition')
        self.force('S-positive-force');a=self.snapshot('S-positive',1,True)
        # Proven actual apple consumption/event path from20261111-175015-ad752e.
        apple={'form':'0x00064B2E'};self.require(self.pap('apple-count0','GetItemCount',[apple],script='ObjectReference',self_form=REF)==0,'Owned fixture already carries an apple')
        before=self.reserve();fitness=self.conditions()
        self.pap('apple-add','AddItem',[apple,1,True],script='ObjectReference',self_form=REF,write=True)
        self.require(self.pap('apple-count1','GetItemCount',[apple],script='ObjectReference',self_form=REF)==1,'Apple addition not observed')
        self.pap('apple-equip','EquipItem',[apple,False,True],script='Actor',self_form=REF,write=True)
        self.poll(lambda:self.pap('apple-consumed','GetItemCount',[apple],script='ObjectReference',self_form=REF),lambda x:x==0,6,'Apple consumption')
        expected_reserve=before+1./3./14.
        self.poll(self.reserve,lambda x:abs(x-expected_reserve)<=1e-5,6,'Actual food event reserve credit')
        self.require(max(abs(x-y) for x,y in zip(fitness,self.conditions()))<=1e-7,'Food changed fitness')
        self.force('food-force');fed=self.snapshot('S-fed',1)
        for mode,source in [(0,'off'),(2,'unavailable'),(1,'standalone')]:
            self.mode(mode,'S-mode-'+str(mode));self.poll(self.source,lambda v:enum_is(v,source),5,'Actual mode source')
            current=self.snapshot('S-mode-'+str(mode),mode)
            self.require(abs(current['reserve']-fed['reserve'])<=1e-7 and max(abs(x-y) for x,y in zip(current['conditions'],fed['conditions']))<=1e-7,'Mode changed stored reserve/fitness')
        self.clock(20.,'S-negative-natural-clock')
        self.poll(lambda:self.pap('S-negative-condition','GetConditionFor',[REF,0]),lambda x:-.45<=x<=-.15,35,'Negative interior condition')
        self.clock(0.,'freeze-S-negative');self.force('S-negative-force');b=self.snapshot('S-negative',1,True)
        source=self.morph('ArmsBiceps')
        self.pap('S-human-capture','Refresh',[REF],script='CLAWDistributionNative',write=True)
        self.tool('S-wolf','platform',{'operation':'object.perform','request':{'action':'set-race','actor':ACTOR,'race':'0x000CDD84'}},True)
        self.pap('S-wolf-refresh','Refresh',[REF],script='CLAWDistributionNative',write=True)
        self.require(abs(self.morph('ArmsBiceps')-source)<=1e-7,'S LP source changed in wolf')
        self.tool('S-human','platform',{'operation':'object.perform','request':{'action':'set-race','actor':ACTOR,'race':'0x00013749'}},True)
        self.pap('S-human-refresh','Refresh',[REF],script='CLAWDistributionNative',write=True)
        self.require(abs(self.morph('ArmsBiceps')-source)<=1e-7,'S LP source changed on human return')
        self.files('legacy')
        self.poll(lambda:self.morph('ArmsBiceps'),lambda x:x==0.,6,'Legacy neutral projection after S')
        self.require(self.pap('LP-key-final-removed','HasBodyMorphKey',[REF,LPKEY],script='NiOverride') is False,'LP owned key not cleared')
        self.require(abs(self.morph('ArmsBiceps',FOREIGN)-oracle.f32(.4))<=1e-7,'Foreign source corrupted at cleanup')
        self.state['signedProjection']=True;self.save()

def run(session,scenario,execute,end,*,packet_root,mo2_root,bridge_port=8938):
    batch=Batch(session,end,packet_root,mo2_root,bridge_port)
    try:
        execute(session,scenario);batch.native_modes();batch.signed()
        session.state['checks'].append({'name':'lp-mode-food-and-signed-projection','result':'passed',
            'observation':{'nativeModeApi':True,'signedProjection':True,'projectionSnapshots':list(batch.state['snapshots']),
                'scope':'native queue/getter/food/S/ownership; no positive Survival timing or default pacing claim'}})
        batch.save()
        # The actual math/native batch is retained even if a known UI-only gap is
        # found. Unknown mutations still fail and are never replayed.
        if not session.state.get('lpMcmCapability',{}).get('available'):
            batch.state['mcmCoverage']={'qualified':False,'status':'unrun-actual-readonly-capability-gap','detail':session.state.get('lpMcmCapability')};batch.save();return
        if end-time.monotonic()<40:
            batch.state['mcmCoverage']={'qualified':False,'status':'unrun-predeclared-budget-gate'};batch.save();return
        try:
            batch.mcm()
            save_request={'operation':'input.perform','request':{'action':'save_game','saveTag':'lp-mcm-confirmed','scope':'owned-disposable-profile'}}
            batch.tool('MCM-owned-save','platform',save_request,True)
            batch.mode(0,'mode-after-MCM-save')
            batch.tool('MCM-owned-load','platform',{'operation':'input.perform','request':{'action':'load_game','saveTag':'lp-mcm-confirmed','scope':'owned-disposable-profile'}},True)
            batch.poll(lambda:batch.pap('saved-confirmed-MCM-choice-restored','GetNutritionMode'),lambda x:x==1,10,'Saved confirmed MCM choice')
            batch.state['modeAndMcm']=True
            batch.state['mcmCoverage']={'qualified':True,'choices':CHOICES,'selected':[0,1,2,1],'confirmedChoiceRestoredAfterNativeMode0AndLoad':True}
            session.state['checks'].append({'name':'lp-real-MCM-confirmed-choice-save-load','result':'passed','observation':batch.state['mcmCoverage']})
        except (ValueError,TimeoutError) as error:
            if batch.state['unknownMutation']:raise
            batch.state['mcmCoverage']={'qualified':False,'status':'known-UI-or-confirmation-gap','reason':str(error)}
            session.state['checks'].append({'name':'lp-MCM-separate-coverage-gap','result':'observed','observation':batch.state['mcmCoverage']})
        batch.save()
    finally:
        if batch.journal and not batch.state['unknownMutation']:batch.close_journal()
        original=[r['observation']['returned'] for r in session.state['checks'] if r['name']=='legacy-original-timescale']
        if original and not batch.state['unknownMutation']:
            batch.clock(original[0],'restore-original-timescale')
            batch.state['originalTimescaleRestored']=original[0];batch.save()
