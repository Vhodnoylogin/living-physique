/* Actual browser DOM and packaged C++/WASM; no host installation or game. */
"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto");
const [built,evidence]=process.argv.slice(2).map(value=>path.resolve(value));
assert.ok(built&&evidence,"Usage: layers-editor.cjs <built plugin> <report.json>");
const playwright=require(process.env.LP_PLAYWRIGHT||"playwright");
const sha=file=>crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");
(async()=>{
  const browser=await playwright.chromium.launch({executablePath:process.env.LP_CHROME,headless:true});
  const errors=[];
  try{
    const page=await browser.newPage();page.on("pageerror",error=>errors.push(String(error)));
    const ids=["activityHead","activityMatrix","morphHead","morphMatrix","rules","globalRules","nutritionRules","rulesSummary","editorStatus"];
    await page.setContent(ids.map(id=>'<div id="'+id+'"></div>').join("")+
      '<select id="maleProfile"></select><select id="femaleProfile"></select><select id="nutritionMode"><option>off</option><option>standalone</option><option>survival</option><option>auto</option></select>');
    for(const name of ["kernel.js","workbench.js","catalog.js","editor.js"])await page.addScriptTag({path:path.join(built,name)});
    const result=await page.evaluate(async()=>{
      const copy=value=>JSON.parse(JSON.stringify(value)),checks=[];
      const check=(value,name)=>{if(!value)throw new Error(name);checks.push(name);};
      const kernel=await LivingPhysiqueWorkbench.Kernel.create(LivingPhysiqueModule);
      const base={settings:LivingPhysiqueCatalog.settings,profiles:LivingPhysiqueCatalog.profiles};
      function mounted(config,id){
        const simulation=new LivingPhysiqueWorkbench.Simulation(kernel,config,id);
        const editor=new LivingPhysiqueEditor.ConfigEditor({simulation:()=>simulation});
        const descriptor=simulation.describe(),labels=Object.fromEntries(descriptor.regionOrder.map(name=>[name,name]));
        editor.mount(simulation,descriptor,labels,{},{});return {simulation,editor};
      }
      for(const profile of base.profiles.filter(item=>item.supported)){
        const {simulation,editor}=mounted(base,profile.id);
        simulation.act("activity",{day:0,activity:"melee",units:1});
        const before=JSON.stringify(simulation.config),draft=editor.draft();
        check(JSON.stringify(simulation.reconfigured(draft).result.morphs)===JSON.stringify(simulation.result.morphs),profile.id+": unchanged DOM draft preserves S projection");
        check(JSON.stringify(simulation.config)===before,profile.id+": draft does not mutate active config");
        check(draft.profiles.find(item=>item.id===profile.id).schema===2,profile.id+": two-layer format retained");
      }
      const definition={schema:2,id:"probe",description:"Editor contract",supported:true,outputs:[{name:"Probe",minimum:-2,maximum:2}],matrices:{
        athletic:{response:"signedSmoothstep",rows:[{output:"PROBE",response:"linear",above:{arms:.2},below:{arms:-.4}}]},
        nutrition:{response:"signedSmoothstep",rows:[{output:"probe",response:"linear",above:{reserve:.5},below:{reserve:-.5}}]}}};
      const config={settings:copy(base.settings),profiles:[definition]};config.settings.maleProfile=config.settings.femaleProfile="probe";
      const {simulation,editor}=mounted(config,"probe"),before=JSON.stringify(simulation.config);
      for(const input of document.querySelectorAll('[data-setting^="morph.Probe.above."],[data-setting^="morph.Probe.below."]'))input.value="0";
      document.querySelector('[data-setting="morph.Probe.above.legs"]').value="0.35";
      document.querySelector('[data-setting="morph.Probe.nutritionAbove"]').value="0";
      document.querySelector('[data-setting="morph.Probe.minimum"]').value="-1.5";
      const draft=editor.draft(),p=draft.profiles[0];
      check(p.matrices.athletic.rows[0].response==="linear","row override survives transient all-zero edits");
      check(JSON.stringify(p.matrices.athletic.rows[0].above)==='{"legs":0.35}'&&!p.matrices.athletic.rows[0].below,"athletic export is sparse");
      check(!p.matrices.nutrition.rows[0].above&&p.matrices.nutrition.rows[0].below.reserve===-.5,"nutrition coefficients edit their own layer");
      check(p.outputs[0].minimum===-1.5,"bounds edit common output");
      check(!p.morphs&&JSON.stringify(simulation.config)===before,"editor preserves schema and active configuration");
      const reparsed=new LivingPhysiqueWorkbench.Simulation(kernel,draft,"probe").describe().profileDefinition;
      check(reparsed.matrices.athletic.rows[0].response==="linear","actual C++ parser retains edited row response");
      for(const input of document.querySelectorAll('[data-setting^="morph.Probe.nutrition"]'))input.value="0";
      const zero=editor.draft().profiles[0].matrices.nutrition.rows;
      check(zero.length===1&&zero[0].response==="linear"&&!zero[0].above&&!zero[0].below,"response-only row retained");
      const inherited=copy(config);delete inherited.profiles[0].matrices.nutrition.rows[0].response;
      const inheritedEditor=mounted(inherited,"probe").editor;
      for(const input of document.querySelectorAll('[data-setting^="morph.Probe.nutrition"]'))input.value="0";
      check(inheritedEditor.draft().profiles[0].matrices.nutrition.rows.length===0,"empty inherited row omitted");
      const legacy={schema:1,id:"probe",description:"Legacy editor",supported:true,morphs:[{name:"Probe",above:{arms:.2},below:{arms:-.4},minimum:-2,maximum:2}]};
      const old=mounted({...config,profiles:[legacy]},"probe");
      document.querySelector('[data-setting="morph.Probe.above.arms"]').value="0.7";
      const oldDraft=old.editor.draft();
      check(oldDraft.profiles[0].morphs[0].above.arms===.7&&!oldDraft.profiles[0].matrices,"legacy editor format retained");
      new LivingPhysiqueWorkbench.Simulation(kernel,oldDraft,"probe");
      return {checks,passed:true,scope:"Actual browser DOM editor plus compiled C++/WASM parser/replay; no model preview, host, engine or game qualification."};
    });
    assert.deepEqual(errors,[]);const report={...result,browser:browser.version(),sources:Object.fromEntries(["kernel.js","workbench.js","catalog.js","editor.js"].map(name=>[name,sha(path.join(built,name))]))};
    fs.mkdirSync(path.dirname(evidence),{recursive:true});fs.writeFileSync(evidence,JSON.stringify(report,null,2)+"\n");console.log(JSON.stringify({passed:true,checks:result.checks.length,report:evidence}));
  }finally{await browser.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
