/* Reproducible photographs of actual Morphbench SDK previews, using the installed
 * plugin's real C++/WASM. No renderer internals or second simulation formula.
 * Optional --config supplies the complete {settings,profiles} envelope.
 */
"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto");
const args={};for(let i=2;i<process.argv.length;i+=2){assert.ok(process.argv[i].startsWith("--")&&process.argv[i+1],"Use --name value pairs");args[process.argv[i].slice(2)]=process.argv[i+1];}
const host=args.url||"http://127.0.0.1:55572";assert.match(host,/^http:\/\/127\.0\.0\.1:\d+\/?$/);
const output=path.resolve(args.output||"target/evidence/current");
require("./paths.cjs").checkEvidence(output);
fs.mkdirSync(output,{recursive:true});
const configBytes=args.config?fs.readFileSync(path.resolve(args.config)):null;
const config=configBytes?JSON.parse(configBytes.toString("utf8").replace(/^\uFEFF/,"")):null;
const scenarioBytes=args.scenario?fs.readFileSync(path.resolve(args.scenario)):null;
const customScenario=scenarioBytes?JSON.parse(scenarioBytes.toString("utf8").replace(/^\uFEFF/,"")):null;
if(customScenario){
 for(const name of ["neutral","trained","rested"]){assert.ok(Array.isArray(customScenario.states?.[name])&&customScenario.states[name].length<=2048,"Each capture state needs a bounded explicit operation list");for(const step of customScenario.states[name])assert.ok(step&&["activity","advance","feed"].includes(step.op),"Only explicit core simulation operations may create capture states");}
 assert.ok(Array.isArray(customScenario.labels)&&customScenario.labels.length===3&&customScenario.labels.every(label=>typeof label==="string"&&label.length<=200),"Custom captures need three literal state labels");
}
const playwright=require(args.playwright||process.env.LP_PLAYWRIGHT||"playwright");
const chrome=args.chrome||process.env.LP_CHROME;
const models={himbo:"HIMBO-5.8/malebody_1.nif",cbbe:"CBBE-2.0.3/femalebody_1.nif","3ba":"3BA-2.48/femalebody_1.nif",bhunp:"BHUNP-3.34-NeverNude/femalebody_1.nif"};
const sha=data=>crypto.createHash("sha256").update(data).digest("hex");
const fixtureBytes=args.fixtures?fs.readFileSync(path.resolve(args.fixtures)):null;
const fixtures=fixtureBytes?JSON.parse(fixtureBytes.toString("utf8")):Object.fromEntries(
 Object.entries(models).map(([profile,model])=>[profile,{model}]));
assert.ok(fixtures&&typeof fixtures==="object"&&!Array.isArray(fixtures),"Expected a fixture map by body profile");
const profiles=(args.profiles||Object.keys(fixtures).join(",")).split(",");
for(const profile of profiles){
 assert.ok(Object.hasOwn(models,profile)&&Object.hasOwn(fixtures,profile),`Unknown or missing fixture for ${profile}`);
 const fixture=fixtures[profile];
 assert.ok(fixture&&typeof fixture.model==="string"&&fixture.model.endsWith(".nif"),`Missing NIF model for ${profile}`);
 if(Object.hasOwn(fixture,"reference"))assert.ok(typeof fixture.reference==="string"&&fixture.reference.endsWith(".nif"));
 if(Object.hasOwn(fixture,"outfit"))assert.equal(typeof fixture.outfit,"boolean");
 if(Object.hasOwn(fixture,"visibleShapes")){
  const names=fixture.visibleShapes;
  assert.ok(Array.isArray(names)&&names.length&&names.every(name=>typeof name==="string"&&name.length)
   &&new Set(names).size===names.length,`Invalid visible shapes for ${profile}`);
 }
}
const scenario={activity:args.activity||"swim",units:Number(args.units||600),trainingDays:Number(args.days||args["training-days"]||30),restDays:Number(args.rest||args["rest-days"]||60)};
assert.ok(Number.isInteger(scenario.trainingDays)&&scenario.trainingDays>=1&&scenario.trainingDays<=3650);
assert.ok(Number.isFinite(scenario.restDays)&&scenario.restDays>=0&&scenario.restDays<=3650);
assert.ok(Number.isFinite(scenario.units)&&scenario.units>0&&scenario.units<=10000);
const report={schema:1,kind:"actual-morphbench-calibration-captures",host,started:new Date().toISOString(),configOverride:args.config||null,configOverrideSha256:configBytes?sha(configBytes):null,scenario,customScenario,customScenarioSha256:scenarioBytes?sha(scenarioBytes):null,gameLaunched:false,profiles:[],pageErrors:[]};
if(fixtureBytes)report.fixtureSha256=sha(fixtureBytes);
const write=(name,data)=>fs.writeFileSync(path.join(output,name),JSON.stringify(data,null,2)+"\n");
const {dot,geometryFrame,normalizedCamera}=require("../../main/web/preview-framing.js");
function verifyProjection(current,reference,camera,zoom,pan){
 const idealPan=normalizedCamera(current,reference,zoom,pan).pan;
 const storedPan=idealPan.map(Math.fround);
 assert.deepEqual(camera.pan,storedPan,"Morphbench did not store the requested float32 pan");
 const panRoundingError=Math.max(...storedPan.map((value,i)=>Math.abs(value-idealPan[i])));
 const effective=current.centre.map((v,i)=>v-reference.axes.right[i]*camera.pan[0]-reference.axes.up[i]*camera.pan[1]);
 const target=reference.centre.map((v,i)=>v-reference.axes.right[i]*pan[0]-reference.axes.up[i]*pan[1]);
 const scale=camera.zoom/current.halfSpan,expected=zoom/reference.halfSpan,originError=Math.max(...[reference.axes.right,reference.axes.up].map(axis=>Math.abs(dot(effective,axis)-dot(target,axis))));
 const landmarkError=Math.max(...reference.landmarks.flatMap(point=>[reference.axes.right,reference.axes.up].map(axis=>Math.abs(dot(point.map((v,i)=>v-effective[i]),axis)*scale-dot(point.map((v,i)=>v-target[i]),axis)*expected))));
 assert.ok(Math.abs(scale-expected)<1e-12&&originError<=panRoundingError+1e-10&&landmarkError<=panRoundingError*expected+1e-10,
  "Public-camera compensation did not preserve fixed neutral world landmarks within the SDK pan precision");
 return {currentCentre:current.centre,currentHalfSpan:current.halfSpan,projectedCentre:[dot(effective,reference.axes.right),dot(effective,reference.axes.up)],scale,scaleError:Math.abs(scale-expected),originError,panRoundingError,neutralLandmarkProjectionError:landmarkError,neutralLandmarksTested:reference.landmarks.length};
}

async function previewGeometry(sdk,preview){
 const {shapes}=await sdk("previews.scene.get",{preview});
 const geometry=[];
 for(const {name,visible} of shapes){
  geometry.push({...await sdk("previews.geometry",{preview,shape:name}),visible});
 }
 return geometry;
}

async function selectVisibleShapes(sdk,preview,visibleShapes){
 if(!visibleShapes)return;
 await sdk("previews.view.set",{preview,visibleShapes});
 const {shapes}=await sdk("previews.scene.get",{preview});
 assert.deepEqual(shapes.filter(shape=>shape.visible).map(shape=>shape.name).sort(),[...visibleShapes].sort());
}

async function run(){
 const context=await playwright.chromium.launchPersistentContext(path.join(output,"chromium-profile"),{executablePath:chrome,headless:true,viewport:{width:Number(args.width||3000),height:Number(args.height||1164)},args:["--enable-unsafe-swiftshader"]});
 try{
  report.browser=context.browser()?.version();const page=context.pages()[0]||await context.newPage();page.on("pageerror",e=>report.pageErrors.push(e.stack||String(e)));
  await page.goto(host+"/",{waitUntil:"networkidle"});await page.locator("#addon-tab-living-physique").click();const iframe=page.locator("iframe.addon-frame");await iframe.waitFor({state:"visible"});
  const frame=await(await iframe.elementHandle()).contentFrame();await frame.waitForFunction(()=>document.getElementById("status")?.textContent.includes("WebAssembly готово"),null,{timeout:30000});
  const sdk=(method,params={})=>frame.evaluate(({method,params})=>MorphbenchAddon.request(method,params),{method,params});
  report.hostInfo=await sdk("host.info");report.frameUrl=frame.url();
  // Capture-only page layout, not a product/renderer change. Keep the sandbox
  // alive in its side panel; devote 2400 x 1000 to three 800px host canvases.
  report.captureLayoutCss='body[data-workspace-addon="true"] .workspace {grid-template-columns:0px minmax(0,1fr) 600px!important;} #model-panel {visibility:hidden!important;}';
  report.captureLayoutApplied=args.layout!=="original";
  if(report.captureLayoutApplied)await page.addStyleTag({content:report.captureLayoutCss});
  await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
  const mainBefore={scene:await sdk("scene.get"),morphs:await sdk("morphs.get"),view:await sdk("view.get")};
  report.source=await frame.evaluate(()=>LivingPhysiqueCatalog.source);
  // This isolated test frame creates fresh owned previews; the application has
  // not opened its pair. Only public SDK handles are used for mutations.
  assert.deepEqual((await sdk("previews.list")).previews,[]);
  for(const profile of profiles){
   const {model,reference,outfit=false,visibleShapes}=fixtures[profile];
   const entry={profile,model,views:[],states:null};
   if(fixtureBytes)entry.fixture=fixtures[profile];
   const handles=[];
   try{
    entry.states=await frame.evaluate(async({config,profile,days,restDays,units,activity,customScenario})=>{
     const api=LivingPhysiqueWorkbench,kernel=await api.Kernel.create(LivingPhysiqueModule),cfg=config||{settings:LivingPhysiqueCatalog.settings,profiles:LivingPhysiqueCatalog.profiles};
     if(customScenario){const states={};for(const name of ["neutral","trained","rested"]){const sim=new api.Simulation(kernel,cfg,profile);for(const step of customScenario.states[name]){const {op,...extra}=step;sim.act(op,extra);}states[name]=sim.snapshot(LivingPhysiqueCatalog.source);}return states;}
     const sim=new api.Simulation(kernel,cfg,profile),neutral=sim.snapshot(LivingPhysiqueCatalog.source);
     for(let i=0;i<days;i++)sim.act("activity",{day:sim.result.day+1,activity,units});
     const trained=sim.snapshot(LivingPhysiqueCatalog.source);sim.act("advance",{day:sim.result.day+restDays});
     return {neutral,trained,rested:sim.snapshot(LivingPhysiqueCatalog.source)};
    },{config,profile,days:scenario.trainingDays,restDays:scenario.restDays,units:scenario.units,activity:scenario.activity,customScenario});
    let neutralReference;
    if(reference){
     const {preview}=await sdk("previews.create",{name:reference});
     try{
      await selectVisibleShapes(sdk,preview,visibleShapes);
      neutralReference=await previewGeometry(sdk,preview);
     }finally{await sdk("previews.close",{preview});}
    }
    for(const stateName of ["neutral","trained","rested"]){
     const {preview}=await sdk("previews.create",{name:model});
     handles.push(preview);
     await selectVisibleShapes(sdk,preview,visibleShapes);
     const present=new Set((await sdk("previews.morphs.get",{preview})).names);
     const entries=Object.entries(entry.states[stateName].result.morphs);
     const missing=entries.filter(([name])=>!present.has(name)).map(([name])=>name);
     if(!outfit)assert.deepEqual(missing,[],`${profile} lacks profile morphs in ${model}`);
     const values=Object.fromEntries(entries.filter(([name])=>present.has(name)));
     assert.ok(Object.keys(values).length,`${profile} fixture ${model} supplies no profile morphs`);
     if(fixtureBytes){
      const coverage={supported:Object.keys(values),missing};
      if(entry.morphCoverage)assert.deepEqual(coverage,entry.morphCoverage);
      entry.morphCoverage=coverage;
     }
     const applied=await sdk("previews.morphs.set",{preview,values});
     if(fixtureBytes){
      for(const [name,value] of Object.entries(values))assert.equal(applied.values[name]??0,value,`${profile}/${stateName}/${name} readback`);
     }
    }
    await sdk("previews.link",{previews:handles,properties:["orientation"]});
    const geometry=[];
    for(let i=0;i<handles.length;i++)geometry.push({state:["neutral","trained","rested"][i],shapes:await previewGeometry(sdk,handles[i])});
    const referenceShapes=neutralReference||geometry[0].shapes;
    entry.presets=(await sdk("previews.view.get",{preview:handles[0]})).presets;
    const views=args.views?args.views.split(","): ["front","side","back"];
    for(const viewName of views){
     const angle={front:0,side:90,back:180,threequarter:35}[viewName];assert.notEqual(angle,undefined);
     for(const framing of (args.framings||"body,torso").split(",")){
      const zoom=framing==="torso"?Number(args.torsoZoom||2):Number(args.zoom||1.25),pan=framing==="torso"?[0,Number(args.torsoPan||-24)]:[0,0];
      // Morphbench normally auto-fits each deformed cloud. Normalize with public
      // detached geometry and public camera setters so comparison retains the
      // NEUTRAL world projection. Camera basis/framing equations were verified
      // read-only against Morphbench view.js/bench.js, never called at runtime.
      const reference=geometryFrame(referenceShapes,angle,0),cameras=[],normalization=[];
      for(let i=0;i<handles.length;i++){const current=geometryFrame(geometry[i].shapes,angle,0),compensation=normalizedCamera(current,reference,zoom,pan);const camera=(await sdk("previews.view.set",{preview:handles[i],yaw:angle,pitch:0,...compensation})).state;cameras.push(camera);normalization.push(verifyProjection(current,reference,camera,zoom,pan));}
      // Labels are capture metadata only, outside the model canvases. Bodies,
      // material, light, geometry and background remain the host render output.
      await page.locator(".addon-preview-caption").evaluateAll((nodes,{profile,framing,viewName,labels})=>nodes.forEach((node,i)=>node.textContent=`${profile.toUpperCase()} · ${labels[i]} · ${viewName} / ${framing}`),{profile,framing,viewName,labels:customScenario?.labels||["Исходная форма",`Пампинг · ${scenario.trainingDays} дней`,`Спад · ${scenario.restDays} дней без активности`]});
      await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
      const filename=`${profile}-${viewName}-${framing}.png`;await page.locator(".addon-preview-grid").screenshot({path:path.join(output,filename)});
      if(entry.views.length===0)await page.screenshot({path:path.join(output,`${profile}-raw-full-page.png`)});
      const centre=reference.centre.map((v,i)=>v-reference.axes.right[i]*pan[0]-reference.axes.up[i]*pan[1]);
      const fixedWorldFrame={method:"Public SDK geometry-derived compensation for Morphbench current-cloud auto-fit; verified fixed neutral world landmarks",yaw:angle,pitch:0,referenceCentre:reference.centre,referenceHalfSpan:reference.halfSpan,requestedZoom:zoom,requestedPan:pan,projectedCentre:[dot(centre,reference.axes.right),dot(centre,reference.axes.up)],scale:zoom/reference.halfSpan};
      const capture={view:viewName,framing,file:filename,sha256:sha(fs.readFileSync(path.join(output,filename))),fixedWorldFrame,cameraNormalization:normalization,cameras};
      if(args.singles==="true"){
       capture.singles=[];
       for(let i=0;i<handles.length;i++){
        const state=["neutral","trained","rested"][i],file=`${profile}-${viewName}-${framing}-${state}.png`;
        // Capture the actual DOM canvas without touching its renderer or pixels.
        await page.locator(".addon-preview-canvas").nth(i).screenshot({path:path.join(output,file)});
        const bytes=fs.readFileSync(path.join(output,file));capture.singles.push({state,file,sha256:sha(bytes),width:bytes.readUInt32BE(16),height:bytes.readUInt32BE(20)});
       }
       assert.ok(capture.singles.every(item=>item.width===capture.singles[0].width&&item.height===capture.singles[0].height),"Overlay comparison requires equal-sized canvas captures");
      }
      entry.views.push(capture);
     }
    }
    const checks=path.join(__dirname,"calibration-checks.cjs");if(fs.existsSync(checks)){const {inspectShapes}=require(checks);entry.geometry=geometry.map(({state,shapes})=>({state,diagnostics:inspectShapes(shapes)}));}
    if(args.strictgeometry==="true"){
     assert.ok(entry.geometry,"Strict geometry requires calibration-checks.cjs");
     for(const state of entry.geometry)for(const shape of state.diagnostics.shapes){assert.equal(shape.trianglesReview.newlyDegenerate,0,`${profile}/${state.state}/${shape.name}: new degenerate triangle`);assert.equal(shape.trianglesReview.opposedNormals,0,`${profile}/${state.state}/${shape.name}: opposed triangle normal`);}
     entry.strictGeometryPassed=true;
    }
    if(args.geometry==="true")write(profile+"-geometry.json",geometry);
    write(profile+"-states.json",entry.states);
   }finally{for(const preview of handles)await sdk("previews.close",{preview});}
   assert.deepEqual((await sdk("previews.list")).previews,[]);report.profiles.push(entry);write("captures.json",report);process.stdout.write(`${profile}: captured ${entry.views.length} actual preview images\n`);
  }
  assert.deepEqual({scene:await sdk("scene.get"),morphs:await sdk("morphs.get"),view:await sdk("view.get")},mainBefore);assert.deepEqual(report.pageErrors,[]);report.mainUnchanged=true;report.passed=true;
 }finally{await context.close();}
}
run().catch(e=>{report.passed=false;report.error=e.stack||String(e);process.exitCode=1;}).finally(()=>{report.finished=new Date().toISOString();write("captures.json",report);process.stdout.write(JSON.stringify({passed:report.passed,profiles:report.profiles.length,report:path.join(output,"captures.json"),error:report.error||null},null,2)+"\n");});
