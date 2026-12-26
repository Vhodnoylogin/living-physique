/* Shared native/WASM arithmetic and detached SDK lifecycle checks. No browser/game claim. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const readline = require("node:readline");
const {spawn} = require("node:child_process");

const root = path.resolve(__dirname, "../../..");
const plugin = path.resolve(process.argv[2] || path.join(root, "target/plugin"));
const cli = process.argv[3] && path.resolve(process.argv[3]);
const previewsOnly = process.argv[2] === "--previews-only";
if (!cli && !previewsOnly) throw new Error("Pass --previews-only or <built-plugin-folder> <native-workbench-cli.exe> [report.json]");
const sha = filename => crypto.createHash("sha256").update(fs.readFileSync(filename)).digest("hex");
const copy = value => JSON.parse(JSON.stringify(value));
const tolerance = 2e-12;
const report = {schema:1, kind:"living-physique-offline-tests", environment:"Node.js detached SDK mock; no browser, renderer or game execution",
  started:new Date().toISOString(), node:process.version, numericTolerance:{absolute:tolerance,relative:tolerance},
  cases:[], assertions:0, nativeRequests:0, wasmRequests:0, maximumNumericDifference:0};
function check(condition, message) {++report.assertions; assert.ok(condition, message);}
function equal(a,b,message) {++report.assertions; assert.deepEqual(a,b,message);}
async function rejected(operation,message) {++report.assertions; await assert.rejects(operation,message);}
async function test(name,operation) {
  const began = Date.now();
  try {await operation();report.cases.push({name,passed:true,milliseconds:Date.now()-began});}
  catch(error) {report.cases.push({name,passed:false,error:error.stack,milliseconds:Date.now()-began});throw error;}
}
function numericCompare(native,wasm,where="response") {
  if(typeof native === "number") {
    check(typeof wasm === "number" && Number.isFinite(wasm), where+" is finite numeric");
    const difference = Math.abs(native-wasm);
    report.maximumNumericDifference = Math.max(report.maximumNumericDifference,difference);
    check(difference <= tolerance*Math.max(1,Math.abs(native),Math.abs(wasm)),where+" within numeric tolerance");
  } else if(Array.isArray(native)) {
    equal(native.length,wasm.length,where+" array length");
    native.forEach((value,index)=>numericCompare(value,wasm[index],where+"["+index+"]"));
  } else if(native && typeof native === "object") {
    equal(Object.keys(native).filter(key=>key!=="state").sort(),Object.keys(wasm).filter(key=>key!=="state").sort(),where+" fields");
    for(const key of Object.keys(native)) if(key!=="state") numericCompare(native[key],wasm[key],where+"."+key);
  } else equal(native,wasm,where);
}
class Native {
  constructor(filename) {
    this.child=spawn(filename,[],{stdio:["pipe","pipe","pipe"],windowsHide:true});
    this.waiting=[];this.stderr="";this.closed=false;
    this.child.stderr.on("data",data=>this.stderr=(this.stderr+data).slice(-65536));
    readline.createInterface({input:this.child.stdout}).on("line",line=>{
      const item=this.waiting.shift();
      if(item){clearTimeout(item.timer);try{item.resolve(JSON.parse(line));}catch(error){item.reject(error);}}
    });
    this.child.on("error",error=>this.fail(error));
    this.child.on("exit",(code,signal)=>{if(!this.closed)this.fail(new Error(`Native CLI exited ${code}/${signal}: ${this.stderr}`));});
  }
  fail(error) {for(const item of this.waiting){clearTimeout(item.timer);item.reject(error);}this.waiting=[];}
  request(value) {
    ++report.nativeRequests;
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>{this.fail(new Error("Native CLI response timeout"));this.child.kill();},15000);
      this.waiting.push({resolve,reject,timer});
      this.child.stdin.write(JSON.stringify(value)+"\n",error=>{if(error)this.fail(error);});
    });
  }
  close(){this.closed=true;this.child.stdin.end();}
}

class MockSdk {
  constructor(names=["A","B"]) {
    this.names=names;this.models=new Map([["foreign",{names:["Other"],values:{Other:0.75}}]]);
    this.calls=[];this.counter=0;this.failClose=new Set();this.failSet=false;
  }
  async request(method,params={}) {
    this.calls.push({method,params:copy(params)});
    if(this.hook) await this.hook(method,params);
    if(method==="previews.create") {
      const preview="owned-"+(++this.counter), names=this.namesForCreate?this.namesForCreate(this.counter):this.names;
      this.models.set(preview,{names:names.slice(),values:{}});return {preview,name:params.name};
    }
    if(method==="previews.link") {
      check(params.previews.every(id=>id.startsWith("owned-")),"Only owned handles linked");
      return copy(params);
    }
    check(method.startsWith("previews."),"Only scoped SDK methods used");
    check(params.preview?.startsWith("owned-"),"Foreign/main model is never a target");
    const model=this.models.get(params.preview);check(model,"Handle exists");
    if(method==="previews.close") {
      if(this.failClose.has(params.preview))throw new Error("Injected cleanup failure");
      this.models.delete(params.preview);return {closed:true};
    }
    if(method==="previews.morphs.get")return copy(model);
    if(method==="previews.morphs.set") {
      if(this.failSet)throw new Error("Injected write failure");
      for(const [name,value] of Object.entries(params.values))if(!model.names.includes(name)||!Number.isFinite(value))throw new Error("Bad morph batch");
      Object.assign(model.values,params.values);return copy(model);
    }
    if(method==="previews.scene.get")return {shapes:[{name:"Body"}]};
    if(method==="previews.geometry") {
      const amount=Object.values(model.values).reduce((sum,value)=>sum+Math.abs(value),0);
      return this.geometry || {name:"Body",space:"model",vertices:[amount,0,0,1,amount,0],baseVertices:[0,0,0,1,0,0],triangles:[],boneNames:[]};
    }
    throw new Error("Unexpected SDK method: "+method);
  }
}
function deferred(){let resolve;const promise=new Promise(value=>{resolve=value;});return {promise,resolve};}

async function previewTests(PreviewPair) {
  await test("batch preserves unrelated sliders and rolls back both windows at a newer revision",async()=>{
    for(const fault of ["none","revision","order","missing","value","rollback"]){
      const sdk=new MockSdk(),pair=new PreviewPair(sdk,["previews.morphs.batch"]);
      const [left,right]=await pair.open("body",["A"]);
      sdk.models.get(left).values.B=.125;
      sdk.models.get(right).values.B=.375;
      const original=sdk.request.bind(sdk), revisions=[];
      let current=true;
      sdk.request=async(method,params)=>{
        if(method!=="previews.morphs.batch")return original(method,params);
        const {inputRevision:revision,updates}=params;
        revisions.push(revision);
        const reply={revision,updates:updates.map(({preview,values})=>{
          const model=sdk.models.get(preview);
          model.values=copy(values);
          return {preview,...copy(model)};
        })};
        if(revision===2){
          current=false;
          if(fault==="revision")reply.revision--;
          if(fault==="order")reply.updates.reverse();
          if(fault==="missing")reply.updates.pop();
          if(fault==="value")reply.updates[0].values.B=0;
        }
        if(fault==="rollback"&&revision===3)reply.updates[1].values.A=.9;
        return reply;
      };
      check(await pair.apply({A:.2}));
      if(fault==="none"){
        equal(await pair.apply({A:.75},()=>current),false);
        equal(revisions,[1,2,3]);
        equal(sdk.models.get(left).values,{B:.125});
        equal(sdk.models.get(right).values,{A:.2,B:.375});
        equal(pair.applied,{A:.2});
        await pair.close();
      }else{
        await rejected(()=>pair.apply({A:.75},()=>current));
        equal(pair.handles,[]);
      }
      equal(sdk.models.size,1);
    }
  });
  await test("invalid or repeated preview IDs never alias the reference",async()=>{
    for(const id of [null,""," ","owned-1"]){
      const sdk=new MockSdk(),pair=new PreviewPair(sdk),request=sdk.request.bind(sdk);
      sdk.request=async(method,args)=>method==="previews.create"&&sdk.counter===1?{preview:id}:request(method,args);
      await rejected(()=>pair.open("body",["A"]));
      equal(sdk.calls.filter(call=>call.method==="previews.close").map(call=>call.params.preview),["owned-1"],"Only the unique acquired handle is closed once");
      check(!sdk.calls.some(call=>call.method==="previews.link"),"Invalid pair never linked");
      equal(sdk.models.size,1,"Foreign preview survives");
    }
  });
  await test("wrong or missing write acknowledgements cannot commit",async()=>{
    for(const corrupt of [
      ()=>undefined,reply=>({...reply,preview:"owned-1"}),reply=>({...reply,names:["a","B"]}),
      reply=>({...reply,values:{A:false,B:.25}}),reply=>({...reply,values:{B:.25}}),
      reply=>({...reply,values:{A:.5}}),reply=>({...reply,values:{A:.5,B:.25,C:1}})
    ]){
      const sdk=new MockSdk(),pair=new PreviewPair(sdk),request=sdk.request.bind(sdk);
      await pair.open("body",["A"]);
      sdk.models.get("owned-2").values.B=.25;
      sdk.request=async(method,args)=>{
        const reply=await request(method,args);
        return method==="previews.morphs.set"?corrupt(reply):reply;
      };
      await rejected(()=>pair.apply({A:.5}));
      equal(pair.applied,null,"No false receipt");
      equal(pair.handles,[],"Uncertain pair disposed");
      equal(sdk.models.size,1,"Foreign preview survives");
    }
  });
  await test("Morphbench omits zero sliders without losing other controls",async()=>{
    const sdk=new MockSdk(),pair=new PreviewPair(sdk),request=sdk.request.bind(sdk);
    await pair.open("body",["A"]);
    const right=sdk.models.get("owned-2");right.values.B=.75;
    sdk.request=async(method,args)=>{
      const reply=await request(method,args);
      if(method==="previews.morphs.set"&&reply.values.A===0){delete reply.values.A;delete right.values.A;}
      return reply;
    };
    await pair.apply({a:.5});
    check(await pair.apply({a:0}),"Missing zero entry is valid");
    equal(right.values,{B:.75},"Non-owned slider preserved");
    equal(pair.applied,{a:0},"Published authored zero");
    await pair.close();
  });
  await test("editor cancellation during read or write cannot publish a stale result",async()=>{
    for(const phase of ["previews.morphs.get","previews.morphs.set"]){
      const sdk=new MockSdk(),pair=new PreviewPair(sdk);
      const handles=await pair.open("body",["A","B"]);
      await pair.apply({A:.1});
      sdk.calls.length=0;
      let current=true;
      sdk.hook=async method=>{if(method===phase)current=false;};
      equal(await pair.apply({B:.25},()=>current),false,"Stale revision is not accepted");
      equal(pair.applied,{A:.1},"The previously confirmed form stays published");
      equal(pair.handles,handles,"A superseded editor draft keeps the same pair");
      equal(sdk.models.get(handles[1]).values.A,.1,"The removed output is restored");
      equal(sdk.models.get(handles[1]).values.B??0,0,"The new output is restored to zero");
      if(phase==="previews.morphs.get"){
        check(!sdk.calls.some(call=>call.method==="previews.morphs.set"),"No stale write");
      }else equal(sdk.calls.filter(call=>call.method==="previews.morphs.set").length,2,"One write and one rollback");
      sdk.hook=null;
      check(await pair.apply({B:.75}),"The latest draft still commits on those handles");
      equal(pair.handles,handles);
      equal(sdk.models.get(handles[1]).values.A??0,0);
      equal(sdk.models.get(handles[1]).values.B,.75);
      equal(sdk.models.get(handles[0]).values,{},"Reference stays neutral");
      await pair.close();
      equal(sdk.models.size,1,"Foreign preview survives");
    }
  });
  await test("an unconfirmed rollback removes only the owned pair",async()=>{
    const sdk=new MockSdk(),pair=new PreviewPair(sdk),request=sdk.request.bind(sdk);
    await pair.open("body",["A"]);
    let writes=0,current=true;
    sdk.request=async(method,args)=>{
      const reply=await request(method,args);
      if(method!=="previews.morphs.set")return reply;
      current=false;
      return ++writes===2?{...reply,values:{A:.5}}:reply;
    };
    await rejected(()=>pair.apply({A:.5},()=>current));
    equal(writes,2,"An actual rollback was attempted");
    equal(pair.handles,[]);
    equal(pair.applied,null);
    equal(sdk.models.size,1,"Foreign preview survives");
  });
  await test("morph identities bind to each TRI spelling and retain the authored desired snapshot",async()=>{
    const sdk=new MockSdk();sdk.namesForCreate=index=>index===1?["Muscle"]:["MUSCLE"];
    const pair=new PreviewPair(sdk);await pair.open("body",["mUsClE"]);
    pair.validateNames(["muscle"]);await pair.apply({mUsClE:.25});
    equal(sdk.models.get("owned-1").values,{},"Reference stays neutral");
    equal(sdk.models.get("owned-2").values,{MUSCLE:.25},"SDK receives the result TRI's exact spelling");
    equal(pair.applied,{mUsClE:.25},"Displayed desired snapshot preserves authored spelling");
    const writes=sdk.calls.filter(call=>call.method==="previews.morphs.set").length;
    await rejected(()=>pair.apply({Muscle:.5,muscle:0}));
    equal(sdk.calls.filter(call=>call.method==="previews.morphs.set").length,writes,"Ambiguous desired values never write");
    await pair.apply({muscle:0});equal(sdk.models.get("owned-2").values,{MUSCLE:0},"Zero clears the same bound morph identity");
    equal(pair.applied,{muscle:0},"Zero desired snapshot remains coherent");
    await pair.close();equal(sdk.models.size,1,"Only the foreign preview remains");
  });
  await test("a smaller profile clears only previously applied morphs in the result preview",async()=>{
    const sdk=new MockSdk(["Arm","Back","Unrelated"]),pair=new PreviewPair(sdk);
    await pair.open("body",["arm","back"]);
    const result=sdk.models.get("owned-2");result.values.Unrelated=.75;
    await pair.apply({arm:.25,back:.5});
    await pair.apply({ARM:.1});
    equal(result.values,{Unrelated:.75,Arm:.1,Back:0},"Removed output is cleared without resetting unrelated sliders");
    equal(pair.applied,{ARM:.1},"Applied snapshot contains only the currently authored outputs");
    equal(sdk.models.get("owned-1").values,{},"Reference stays neutral");
    await pair.close();
  });
  await test("ambiguous actual TRI morph identities fail before any morph write",async()=>{
    for(const names of [["Muscle","muscle"],["Muscle","Muscle"]]){
      const sdk=new MockSdk();sdk.namesForCreate=index=>index===1?["Muscle"]:names;
      const pair=new PreviewPair(sdk);await rejected(()=>pair.open("body",["Muscle"]));
      check(!sdk.calls.some(call=>call.method==="previews.morphs.set"),"Ambiguous model is never written");
      equal(pair.handles,[],"Failed binding closes owned handles");equal(sdk.models.size,1,"Foreign preview survives");
    }
  });
  await test("owned comparison preserves the neutral world scale",async()=>{
    const sdk=new MockSdk(),request=sdk.request.bind(sdk),cameras=new Map();
    sdk.request=async(method,params={})=>{
      if(method==="previews.view.get")return {state:cameras.get(params.preview)||{yaw:0,pitch:0,zoom:1,pan:[0,0],focus:null,colliders:false}};
      if(method==="previews.view.set"){const {preview,...state}=params;cameras.set(preview,state);return {state};}
      if(method==="previews.geometry"){
        const changed=params.preview==="owned-2";
        return {vertices:changed?[2,0,0,5,0,0,2,0,3]:[0,0,0,1,0,0,0,0,1],triangles:[0,1,2]};
      }
      return request(method,params);
    };
    const pair=new PreviewPair(sdk);await pair.open("body",["A"]);await pair.apply({A:0.5});
    await pair.frame();
    equal(cameras.get("owned-1"),{yaw:0,pitch:0,zoom:1,pan:[0,0]},"Neutral camera remains the reference");
    equal(cameras.get("owned-2"),{yaw:0,pitch:0,zoom:3,pan:[-3,1]},"Deformed-cloud auto-fit is compensated in world coordinates");
    await pair.close();equal(sdk.models.size,1,"Camera work leaves no owned preview leak");
    await rejected(()=>pair.frame());
  });
  await test("scoped pair writes and documented flat geometry",async()=>{
    const sdk=new MockSdk(),pair=new PreviewPair(sdk);
    await pair.open("body_1.nif",["A","B"]);await pair.apply({A:0.25,B:0});
    equal(sdk.models.get("owned-1").values,{},"Reference preview remains neutral");
    equal(sdk.models.get("owned-2").values,{A:0.25,B:0},"Result preview receives full profile");
    const measurement=await pair.measure();
    equal(measurement.resource,"body_1.nif","Geometry report names the actual opened resource");
    equal(measurement.shapes[0].vertices,2,"Flat XYZ arrays count vertices, not scalars");
    equal(measurement.shapes[0].changed,2,"Both displaced vertices measured");
    equal(measurement.shapes[0].maxDisplacement,0.25,"Maximum displacement");
    equal(measurement.shapes[0].rmsDisplacement,0.25,"RMS divides by vertex count");
    await pair.close();equal(pair.handles,[],"Owned pair closed");
    equal(pair.resource,null,"Closed preview clears resource metadata");
    equal(sdk.models.get("foreign"),{names:["Other"],values:{Other:0.75}},"Foreign preview remains untouched");
  });
  await test("missing profile morph rejects before any write",async()=>{
    const sdk=new MockSdk();sdk.namesForCreate=index=>index===1?["A","B"]:["A"];
    const pair=new PreviewPair(sdk);
    await rejected(()=>pair.open("body_1.nif",["A","B"]));
    check(!sdk.calls.some(call=>call.method==="previews.morphs.set"),"No partial profile write");
    equal(pair.handles,[],"Failed opening cleans only its previews");equal(sdk.models.size,1,"Foreign handle survives");
  });
  await test("invalid batch is atomic",async()=>{
    const sdk=new MockSdk(),pair=new PreviewPair(sdk);await pair.open("body",["A","B"]);
    await rejected(()=>pair.apply({A:0.5,Missing:0.5}));
    equal(sdk.models.get("owned-2").values,{},"Valid member is not applied when another is invalid");
    check(!sdk.calls.some(call=>call.method==="previews.morphs.set"),"Invalid batch stays outside host");await pair.close();
  });
  await test("queued apply invalidated by close",async()=>{
    const sdk=new MockSdk(),pair=new PreviewPair(sdk);await pair.open("body",["A"]);
    const applying=pair.apply({A:0.5}),closing=pair.close();
    await rejected(()=>applying);await closing;
    check(!sdk.calls.some(call=>call.method==="previews.morphs.set"),"Stale queued apply never writes");equal(pair.handles,[],"Close completes");
  });
  await test("in-flight apply invalidated and cleaned",async()=>{
    const sdk=new MockSdk(),pair=new PreviewPair(sdk);await pair.open("body",["A"]);
    const entered=deferred(),release=deferred();
    sdk.hook=async method=>{if(method==="previews.morphs.set"){entered.resolve();await release.promise;}};
    const applying=pair.apply({A:0.5});await entered.promise;const closing=pair.close();release.resolve();
    await rejected(()=>applying);await closing;
    equal(pair.handles,[],"In-flight stale result disposed");equal(pair.applied,null,"No stale apply acknowledgement");equal(sdk.models.size,1,"Foreign handle survives race");
  });
  await test("cleanup failure retains exact owned handle for retry",async()=>{
    const sdk=new MockSdk(),pair=new PreviewPair(sdk);await pair.open("body",["A"]);
    sdk.failClose.add("owned-1");await rejected(()=>pair.close());
    equal(pair.handles,["owned-1"],"Failed cleanup retains ownership");equal(pair.names,[],"Failed closure cannot be written");
    sdk.failClose.clear();await pair.close();equal(pair.handles,[],"Retry closes retained owner");equal(sdk.models.size,1,"Only foreign preview remains");
  });
  await test("write failure closes owned pair",async()=>{
    const sdk=new MockSdk(),pair=new PreviewPair(sdk);await pair.open("body",["A"]);sdk.failSet=true;
    await rejected(()=>pair.apply({A:0.5}));equal(pair.applied,null,"Failed write not acknowledged");equal(pair.handles,[],"Uncertain pair disposed");equal(sdk.models.size,1,"Foreign handle remains");
  });
  await test("open cancelled during asynchronous creation",async()=>{
    const sdk=new MockSdk(),pair=new PreviewPair(sdk),entered=deferred(),release=deferred();
    sdk.hook=async method=>{if(method==="previews.create"){entered.resolve();await release.promise;}};
    const opening=pair.open("body",["A"]);await entered.promise;const closing=pair.close();release.resolve();
    await rejected(()=>opening);await closing;equal(pair.handles,[],"Cancelled created handle cleaned");equal(sdk.models.size,1,"No owned preview leaked");
  });
  await test("geometry changes during read invalidate measurement",async()=>{
    const sdk=new MockSdk(),pair=new PreviewPair(sdk);await pair.open("body",["A"]);await pair.apply({A:0.25});
    sdk.hook=async(method,params)=>{if(method==="previews.geometry")sdk.models.get(params.preview).values.A=0.5;};
    await rejected(()=>pair.measure());await pair.close();
  });
  await test("malformed geometry rejected",async()=>{
    const sdk=new MockSdk(),pair=new PreviewPair(sdk);await pair.open("body",["A"]);await pair.apply({A:0.25});
    for(const geometry of [
      {vertices:[0,0],baseVertices:[0,0]},
      {vertices:[0,0,0],baseVertices:[0,0]},
      {vertices:[0,NaN,0],baseVertices:[0,0,0]},
      {vertices:[[0,0,0]],baseVertices:[[0,0,0]]}
    ]){sdk.geometry=geometry;await rejected(()=>pair.measure());}
    await pair.close();
  });
}

async function main() {
  if(previewsOnly){
    require(path.join(root,"src/main/web/preview-framing.js"));
    await previewTests(require(path.join(root,"src/main/web/workbench.js")).PreviewPair);
    report.passed=true;
    return;
  }
  const kernelPath=path.join(plugin,"kernel.js"), sourcePath=path.join(plugin,"source.json");
  report.inputs={plugin,cli,nativeCliSha256:sha(cli),kernelAssetSha256:sha(kernelPath),sourceLockSha256:sha(sourcePath),source:JSON.parse(fs.readFileSync(sourcePath,"utf8"))};
  require(path.join(plugin,"catalog.js"));
  const catalog=globalThis.LivingPhysiqueCatalog,config={settings:catalog.settings,profiles:catalog.profiles};
  require(path.join(plugin,"preview-framing.js"));
  const {Kernel,Simulation,PreviewPair}=require(path.join(plugin,"workbench.js"));
  const sequence=require(path.join(plugin,"sequence.js"));
  const factory=require(kernelPath);
  // Record the exact compiled bytes consumed by the real synchronous constructor.
  // Emscripten SINGLE_FILE can use an escaped binary string rather than base64.
  const originalModule=WebAssembly.Module;
  let kernel;
  WebAssembly.Module=new Proxy(originalModule,{construct(target,args){
    report.inputs.embeddedWasmSha256=crypto.createHash("sha256").update(Buffer.from(args[0])).digest("hex");
    report.inputs.embeddedWasmBytes=args[0].byteLength;
    return Reflect.construct(target,args,target);
  }});
  try {kernel=await Kernel.create(factory);} finally {WebAssembly.Module=originalModule;}
  check(typeof report.inputs.embeddedWasmSha256==="string","Actual WASM constructor input was recorded");
  const native=new Native(cli);
  const base=(profile,op,extra={})=>({schema:1,op,config,profile,...extra});
  const wasm=request=>{++report.wasmRequests;return kernel.request(request);};
  const both=async request=>{const n=await native.request(request),w=wasm(request);check(n.ok,"Native operation accepted");numericCompare(n,w);return {n,w};};
  const invalid=async request=>{
    const n=await native.request(request);check(!n.ok && typeof n.error==="string","Native rejects invalid request");
    ++report.wasmRequests;++report.assertions;assert.throws(()=>kernel.request(request),"WASM rejects invalid request");
  };
  try {
    await test("shared signed matrices and action diagnostics",async()=>{
      const description=(await both(base("cbbe","describe"))).w;
      equal(description.regionOrder,["arms","shoulders","chest","core","back","legs"],"Matrix columns have an explicit canonical order");
      equal(description.clock.activityAdvancesTime,false,"Activity quantities never imply wall-clock time");
      const arms=description.morphMatrix.rows.find(row=>row.name==="Arms");
      check(arms.above[0]<0&&arms.below[0]>0,"Signed matrix retains inverse CBBE Arms polarity");
      const run=description.activityMatrix.rows.find(row=>row.activity==="run");
      equal(run.unit,"realSeconds","Locomotion uses measured seconds");equal(run.perUnit[5],0.003,"Matrix exposes real native regional load");
      const sim=new Simulation(kernel,config,"cbbe"),before=copy(sim.snapshot(report.inputs.source));
      const preview=sim.call("activity",{day:0,activity:"run",units:10000});
      equal(sim.snapshot(report.inputs.source),before,"Dry-run leaves encoded state and trace unchanged");
      equal(preview.effects.regions.legs.acceptedLoad,1,"Accepted load respects regional quota");
      check(preview.effects.regions.legs.cappedLoad>0,"Excess matrix demand is reported separately");
      const committed=sim.act("activity",{day:0,activity:"run",units:10000});
      equal(committed.state,preview.state,"Prediction and committed C++ action produce the same state");
      const exhausted=sim.call("activity",{day:0,activity:"run",units:10000});
      equal(exhausted.effects.regions.legs.acceptedLoad,0,"Preview exposes exhausted daily quota");
      const renewed=sim.call("activity",{day:1,activity:"run",units:10000});
      equal(renewed.effects.regions.legs.acceptedLoad,1,"Preview includes midnight quota reset");
    });
    for(const profile of config.profiles.filter(item=>item.supported)) {
      await test(profile.id+": training, quota, grace, mixed regions and decline",async()=>{
        let {n,w}=await both(base(profile.id,"initial",{day:10}));
        equal(Object.values(w.morphs).every(value=>value===0),true,"Initial owned morphs are zero");
        const initial=copy(w);
        ({n,w}=await both(base(profile.id,"advance",{state:n.state,day:11})));
        check(Object.values(w.regions).every(region=>region.condition===0),"Exact grace boundary has no decline");
        ({n,w}=await both(base(profile.id,"activity",{state:n.state,day:11,activity:"run",units:10000})));
        check(w.regions.legs.condition>0,"Running trains legs");equal(w.regions.arms.condition,0,"Running leaves arm condition unchanged at grace boundary");
        const capped=w.regions.legs.condition;
        ({n,w}=await both(base(profile.id,"activity",{state:n.state,day:11,activity:"run",units:10000})));
        equal(w.regions.legs.condition,capped,"Repeated same-day load is capped");equal(w.regions.legs.dailyLoad,config.settings.rules.dailyLimit,"Regional daily quota reached");
        ({n,w}=await both(base(profile.id,"activity",{state:n.state,day:11.75,activity:"run",units:1})));
        equal(w.regions.legs.lastActiveDay,11.75,"Positive capped activity refreshes grace");
        for(let day=12;day<=40;day++) {
          for(const activity of ["run","melee","archery","block","swim","powerAttack"]){
            const request=base(profile.id,"activity",{state:n.state,day,activity,units:500});
            ({n,w}=await both(request));
          }
        }
        check(Object.values(w.regions).every(region=>region.condition>0),"Mixed training develops every region");
        const nativeRest=await native.request(base(profile.id,"advance",{state:n.state,day:200}));
        const wasmRest=wasm(base(profile.id,"advance",{state:w.state,day:200}));numericCompare(nativeRest,wasmRest);n=nativeRest;w=wasmRest;
        check(Object.values(w.regions).every(region=>region.condition<0),"Long inactivity can decline below starting shape");
        check(Object.values(w.regions).every(region=>region.condition>=-1 && region.condition<=1),"Condition bounds hold");
        for(const op of ["evaluate","encode","decode"]){
          const nr=await native.request(base(profile.id,op,{state:n.state})),wr=wasm(base(profile.id,op,{state:w.state}));
          equal(nr.state,n.state,"Native state codec exact roundtrip");equal(wr.state,w.state,"WASM state codec exact roundtrip");numericCompare(nr,wr);
        }
        const crossNative=await native.request(base(profile.id,"decode",{state:w.state}));
        const crossWasm=wasm(base(profile.id,"decode",{state:n.state}));
        equal(crossNative.state,w.state,"Native reads exact WASM LPST bytes");equal(crossWasm.state,n.state,"WASM reads exact native LPST bytes");
        numericCompare(crossNative,{...w,effects:null});numericCompare(crossWasm,{...n,effects:null});
        await invalid(base(profile.id,"advance",{state:initial.state,day:9}));
        await invalid(base(profile.id,"activity",{state:initial.state,day:10,activity:"missing",units:1}));
        for(const units of [-1,0,10001])await invalid(base(profile.id,"activity",{state:initial.state,day:10,activity:"run",units}));
      });
    }
    await test("all LPST byte flips and every truncated prefix rejected",async()=>{
      const {n}=await both(base("himbo","initial",{day:1}));
      for(let index=0;index<n.state.length;index++) {
        const bytes=n.state.slice();bytes[index]^=1;
        await invalid(base("himbo","decode",{state:bytes}));
        await invalid(base("himbo","decode",{state:n.state.slice(0,index)}));
      }
      for(const value of [-1,256,0.5,"0",null]){const bytes=n.state.slice();bytes[30]=value;await invalid(base("himbo","decode",{state:bytes}));}
    });
    await test("configuration failures remain atomic in Simulation",async()=>{
      const simulation=new Simulation(kernel,config,"himbo"),snapshot=copy(simulation.snapshot(report.inputs.source));
      ++report.assertions;assert.throws(()=>simulation.act("activity",{day:0,activity:"run",units:-1}));
      equal(simulation.snapshot(report.inputs.source),snapshot,"Invalid action leaves state and trace unchanged");
      ++report.assertions;assert.throws(()=>simulation.setProfile("unp"));
      equal(simulation.snapshot(report.inputs.source),snapshot,"Unsupported profile leaves state/profile unchanged");
      const bad=copy(config);bad.settings.rules.gain.armz=1;
      ++report.assertions;assert.throws(()=>simulation.import(bad));
      equal(simulation.snapshot(report.inputs.source),snapshot,"Invalid configuration import is atomic");
      const duplicate=copy(config);duplicate.profiles.push(copy(duplicate.profiles[0]));
      await invalid(base("himbo","initial",{day:0,config:duplicate}));
      await invalid(base("unp","initial",{day:0}));
      const unsupported=copy(config);unsupported.settings.femaleProfile="unp";
      await invalid(base("himbo","initial",{day:0,config:unsupported}));
      const disabled=copy(config);disabled.settings.enabled=false;
      await invalid(base("himbo","initial",{day:0,config:disabled}));
      simulation.act("activity",{day:0,activity:"run",units:100});
      const trained=simulation.snapshot(report.inputs.source);simulation.import(trained);
      equal(simulation.result.state,trained.state,"Actual snapshot import restores encoded state");
      equal(simulation.profile,trained.profile,"Actual snapshot import restores profile");
    });
    await test("optional nutrition shares native/WASM food balance and leaves fitness independent",async()=>{
      const cfg=copy(config);cfg.settings.nutrition={mode:"standalone",basalPerDay:3,reserveDays:14,foodPortion:1,maxMeal:8};
      const req=(op,extra={})=>base("himbo",op,{config:cfg,...extra});
      const description=(await both(req("describe"))).w;
      equal(description.stateCodec.bytes,192,"Current state includes bounded nutrition state");
      equal(description.nutrition.mode,"standalone","Native description returns editable nutrition rules");
      let state=(await both(req("initial",{day:0}))).w;
      const fed=(await both(req("feed",{state:state.state,day:0,portions:6}))).w;
      check(fed.nutrition.reserve>0,"Food adds reserve at the current day");
      equal(fed.regions,state.regions,"A meal itself does not train or age muscles");
      equal(fed.day,0,"Food does not invent elapsed time");
      const hungry=(await both(req("advance",{state:state.state,day:7}))).w;
      check(hungry.nutrition.reserve<0,"No food over elapsed days causes visual depletion");
      const half=(await both(req("advance",{state:state.state,day:3.5}))).w;
      const split=(await both(req("advance",{state:half.state,day:7}))).w;
      numericCompare(hungry.nutrition,split.nutrition,"Partition-invariant nutrition depletion");
      let balanced=state,excess=state;
      for(let day=1;day<=14;day++){
        balanced=(await both(req("feed",{state:balanced.state,day,portions:3}))).w;
        excess=(await both(req("feed",{state:excess.state,day,portions:6}))).w;
      }
      check(Math.abs(balanced.nutrition.reserve)<tolerance,"Default daily requirement balances food at the tested cadence");
      check(excess.nutrition.reserve>0.99,"Repeated surplus reaches the bounded fat endpoint");
      equal(excess.regions,balanced.regions,"Surplus nutrition does not change the six muscle states");
      const off=copy(cfg);off.settings.nutrition.mode="off";
      const disabled=(await both(base("himbo","advance",{config:off,state:excess.state,day:40}))).w;
      equal(disabled.nutrition.reserve,excess.nutrition.reserve,"Disabled nutrition preserves reserve without consuming elapsed demand");
      equal(disabled.nutrition.source,"off","Disabled source is explicit");
      const noFat=(await both(base("himbo","evaluate",{config:off,state:excess.state}))).w;
      check(Object.keys(excess.morphs).some(name=>excess.morphs[name]!==noFat.morphs[name]),"Authored nutrition targets affect actual projection when enabled");
      for(const portions of [-1,0,8.01])await invalid(req("feed",{state:state.state,day:0,portions}));
    });
    await test("activity expends body reserve after the regional muscle quota is exhausted",async()=>{
      const cfg=copy(config);cfg.settings.nutrition={mode:"standalone",basalPerDay:3,reserveDays:14,foodPortion:1,maxMeal:8};
      cfg.settings.activities.run.energyPerUnit=0.001;
      const req=(op,extra={})=>base("himbo",op,{config:cfg,...extra});
      const description=(await both(req("describe"))).w;
      equal(description.activityMatrix.rows.find(row=>row.activity==="run").energyPerUnit,0.001,"Editable per-activity energy comes from C++ description");
      let state=(await both(req("initial",{day:0}))).w;
      for(let meal=0;meal<5;meal++)state=(await both(req("feed",{state:state.state,day:0,portions:8}))).w;
      const first=(await both(req("activity",{state:state.state,day:0,activity:"run",units:10000}))).w;
      const second=(await both(req("activity",{state:first.state,day:0,activity:"run",units:10000}))).w;
      check(first.nutrition.reserve<state.nutrition.reserve,"Exercise reduces positive fat reserve");
      check(second.nutrition.reserve<first.nutrition.reserve,"Further exercise still burns energy at a muscle-growth cap");
      equal(second.regions.legs.condition,first.regions.legs.condition,"Same-day muscle gain remains capped");
      equal(second.effects.regions.legs.acceptedLoad,0,"Energy burn does not invent additional accepted muscle load");
      equal(second.day,0,"Exercise quantities do not secretly advance time");
      const off=copy(cfg);off.settings.nutrition.mode="off";
      const disabled=(await both(base("himbo","activity",{config:off,state:state.state,day:0,activity:"run",units:10000}))).w;
      equal(disabled.nutrition.reserve,state.nutrition.reserve,"Disabled nutrition ignores the activity energy column");
      const free=copy(cfg);free.settings.activities.run.energyPerUnit=0;
      const noCost=(await both(base("himbo","activity",{config:free,state:state.state,day:0,activity:"run",units:10000}))).w;
      equal(noCost.nutrition.reserve,state.nutrition.reserve,"An explicit zero-cost activity does not burn reserve");
    });
    await test("Survival samples select availability without duplicating standalone hunger",async()=>{
      const cfg=copy(config);cfg.settings.nutrition={mode:"survival",basalPerDay:3,reserveDays:14,foodPortion:1,maxMeal:8};
      const req=(op,extra={})=>base("cbbe",op,{config:cfg,...extra});
      const start=(await both(req("initial",{day:0}))).w;
      equal(start.nutrition.source,"unavailable","Missing explicit Survival is not silently standalone");
      const missing=(await both(req("advance",{state:start.state,day:14}))).w;
      equal(missing.nutrition.reserve,0,"Missing Survival never fabricates starvation");
      const wellFed={available:true,enabled:true,hunger:0,wellFedThreshold:0.08};
      const stable=(await both(req("advance",{state:start.state,day:14,survival:wellFed}))).w;
      equal(stable.nutrition.reserve,0,"Well-fed Survival replaces standalone basal demand");
      const starving={...wellFed,hunger:1};
      const depleted=(await both(req("advance",{state:start.state,day:14,survival:starving}))).w;
      equal(depleted.nutrition.reserve,-1,"Maximum sampled Survival hunger drains the bounded reserve");
      const relief=(await both(req("feed",{state:depleted.state,day:14,portions:6,survival:starving}))).w;
      equal(relief.nutrition.reserve,depleted.nutrition.reserve,"A hungry meal leaves ordinary hunger relief to Survival");
      const surplus=(await both(req("feed",{state:start.state,day:0,portions:6,survival:wellFed}))).w;
      check(surplus.nutrition.reserve>0,"Eating in the sampled well-fed band may add surplus");
      const automatic=copy(cfg);automatic.settings.nutrition.mode="auto";
      const fallback=(await both(base("cbbe","advance",{config:automatic,state:start.state,day:7}))).w;
      equal(fallback.nutrition.source,"standalone","Auto selects standalone when the optional provider is absent");
      const broken=(await both(base("cbbe","advance",{config:automatic,state:start.state,day:7,survival:{available:false,enabled:true,hunger:0}}))).w;
      equal(broken.nutrition.source,"unavailable","An enabled but unavailable provider never falls back to duplicate hunger");
      equal(broken.nutrition.reserve,0,"Broken enabled provider preserves nutrition while fitness still advances");
      check(broken.regions.legs.condition<0,"Unavailable nutrition does not stop unrelated fitness simulation");
      const unknownMode=(await both(base("cbbe","advance",{config:automatic,state:start.state,day:7,survival:{available:false,enabled:false,modeKnown:false,hunger:0}}))).w;
      equal(unknownMode.nutrition.source,"unavailable","Loaded provider with an unreadable enabled flag never becomes standalone");
      equal(unknownMode.nutrition.reserve,0,"Unknown provider mode cannot charge an invented food balance");
    });
    await test("legacy LPST state migrates across both consumers without inventing nutrition history",async()=>{
      const current=(await both(base("himbo","initial",{day:12.5}))).w;
      const bytes=Buffer.from(current.state.slice(0,172));
      bytes.writeUInt32LE(1,4);bytes.writeUInt32LE(160,8);
      let checksum=2166136261;for(const value of bytes)checksum=Math.imul(checksum^value,16777619)>>>0;
      const suffix=Buffer.alloc(4);suffix.writeUInt32LE(checksum);
      const legacy=[...Buffer.concat([bytes,suffix])];equal(legacy.length,176,"Constructed schema1 codec fixture");
      const migrated=(await both(base("himbo","decode",{state:legacy}))).w;
      equal(migrated.state,current.state,"Migration preserves muscle fields and initializes neutral nutrition at save time");
      equal(migrated.nutrition.reserve,0,"No invented prior food balance");
      equal(migrated.nutrition.day,12.5,"Migration anchors the nutrition clock to the original save");
    });
    await test("editing rules replays explicit work without accumulating it or trusting historic logs",async()=>{
      const simulation=new Simulation(kernel,config,"himbo");
      for(let day=1;day<=10;day++)simulation.act("activity",{day,activity:"swim",units:600});
      const before=copy(simulation.snapshot(report.inputs.source)),edited=copy(config);
      edited.settings.rules.gain.chest=0.6;
      const replay=simulation.reconfigured(edited);
      equal(simulation.snapshot(report.inputs.source),before,"Candidate editing leaves the preceding state/config/scenario untouched");
      check(replay.result.regions.chest.condition>simulation.result.regions.chest.condition,"Edited growth visibly changes the retained scenario");
      equal(replay.result.day,simulation.result.day,"Replaying does not append elapsed time");
      equal(replay.result.regions.legs,simulation.result.regions.legs,"An isolated rate edit leaves another region unchanged");
      equal(replay.reconfigured(edited).result.state,replay.result.state,"Repeating the same edit does not accumulate training twice");
      const reportCopy=replay.snapshot(report.inputs.source),restored=new Simulation(kernel,config,"himbo");
      restored.import(reportCopy);equal(restored.result.state,replay.result.state,"Editable report restores a verified replay and state");
      const tampered=copy(reportCopy);tampered.scenario.steps[0].day=999;
      const restoredBefore=copy(restored.snapshot(report.inputs.source));
      ++report.assertions;assert.throws(()=>restored.import(tampered));
      equal(restored.snapshot(report.inputs.source),restoredBefore,"Inconsistent replay import leaves prior result intact");
      const anchored=copy(reportCopy);delete anchored.scenario;anchored.trace=[{op:"activity",day:0,units:1e10}];
      restored.import(anchored);
      equal(restored.result.state,replay.result.state,"Legacy reports anchor on authoritative bytes, not untrusted trace");
      equal(restored.scenario.steps,[],"Missing history is not reconstructed");
      const anchoredEdit=restored.reconfigured(edited);
      equal(anchoredEdit.result.state,restored.result.state,"Editing a legacy anchor invents no past work");
    });
    await test("ordered interaction quantities replay as exact native commands",async()=>{
      const cfg=copy(config);
      cfg.settings.nutrition.mode="standalone";
      cfg.settings.nutrition.foodPortion=1.25;
      const survival={available:false,enabled:false,hunger:0,wellFedThreshold:.2};
      const definition={steps:sequence.example,survival};
      const events=[
        {op:"activity",day:0,activity:"swim",units:300},
        {op:"activity",day:0,activity:"melee",units:120},
        ...Array.from({length:4},()=>({op:"feed",day:0,portions:1.25})),
        {op:"advance",day:30/1440}
      ];
      for(const profile of cfg.profiles.filter(profile=>profile.supported)){
        const mixed=sequence.replay(kernel,cfg,profile.id,definition);
        equal(mixed.scenario.steps,events.map(event=>({...event,survival})),"Transport preserves step order, workload and time");
        let result=(await both(base(profile.id,"initial",{config:cfg,day:0,survival}))).w;
        for(const {op,...extra} of events)result=(await both(base(profile.id,op,{config:cfg,state:result.state,survival,...extra}))).w;
        equal(mixed.result,result,"All resulting fields equal the separately constructed WASM replay after native comparison");
        equal(sequence.replay(kernel,cfg,profile.id,definition).result,mixed.result,"Running twice begins at the same initial body");
      }
      const explicit=copy(definition);
      explicit.steps[1]={kind:"activity",activity:"melee",quantity:120,unit:"events"};
      equal(sequence.replay(kernel,cfg,"himbo",explicit).result,sequence.replay(kernel,cfg,"himbo",definition).result,"Confirmed hits and the equivalent modeled cadence agree");
      const reversed=copy(explicit);
      reversed.steps[3].quantity=3*1440;
      const after=sequence.replay(kernel,cfg,"himbo",reversed);
      reversed.steps.unshift(reversed.steps.pop());
      const before=sequence.replay(kernel,cfg,"himbo",reversed);
      equal(after.result.day,before.result.day,"Both scenarios span the same game time");
      check(after.result.regions.arms.condition<before.result.regions.arms.condition,"Time before and after a workout has different consequences");
      for(const bad of [{kind:"food",quantity:1.5},{kind:"activity",activity:"melee",quantity:10,unit:"minutes",hitsPerMinute:0},{kind:"activity",activity:"swim",quantity:5,unit:"events"}]){
        ++report.assertions;assert.throws(()=>sequence.replay(kernel,cfg,"himbo",{steps:[explicit.steps[0],bad],survival}),/Шаг 2/);
      }
      ++report.assertions;assert.throws(()=>sequence.replay(kernel,cfg,"himbo",{steps:[{kind:"food",quantity:2048},explicit.steps[0]],survival}),/Шаг 2.*2048/);
    });
    await test("movement and combat classifiers are the native C++ functions",async()=>{
      const sample={seconds:1,distance:100,sameSpace:true,paused:false,mounted:false,swimming:false,sprinting:false,sneaking:false,running:true,locomoting:true};
      equal((await both({schema:1,op:"movement",sample,tickSeconds:1})).w.activity,"run","Valid run");
      for(const changes of [{locomoting:false},{paused:true},{mounted:true},{sameSpace:false},{distance:5000},{distance:0},{seconds:4}])
        equal((await both({schema:1,op:"movement",sample:{...sample,...changes},tickSeconds:1})).w.activity,"","Excluded sample");
      equal((await both({schema:1,op:"movement",sample:{...sample,swimming:true,sprinting:true},tickSeconds:1})).w.activity,"swim","Swimming precedence");
      for(const [flags,expected] of [
        [{ranged:true,melee:false,unarmed:false,power:false,bash:true},"melee"],
        [{ranged:true,melee:false,unarmed:false,power:true,bash:false},"archery"],
        [{ranged:false,melee:false,unarmed:true,power:true,bash:false},"powerAttack"],
        [{ranged:false,melee:false,unarmed:false,power:false,bash:false},""]
      ])equal((await both({schema:1,op:"combat",...flags})).w.activity,expected,"Combat source classification");
    });
    await previewTests(PreviewPair);
    report.passed=true;
  } finally {native.close();}
}

main().catch(error=>{report.passed=false;report.error=error.stack;process.exitCode=1;console.error(error.stack);}).finally(()=>{
  report.finished=new Date().toISOString();report.caseCount=report.cases.length;
  if(previewsOnly)return console.log(JSON.stringify({kind:"source-preview-tests",passed:report.passed,cases:report.caseCount,assertions:report.assertions}));
  const output=process.argv[4]?path.resolve(process.argv[4]):path.join(root,"target/test-results/offline.json");fs.mkdirSync(path.dirname(output),{recursive:true});fs.writeFileSync(output,JSON.stringify(report,null,2)+"\n");
  console.log(JSON.stringify({passed:report.passed,cases:report.caseCount,assertions:report.assertions,nativeRequests:report.nativeRequests,wasmRequests:report.wasmRequests,maximumNumericDifference:report.maximumNumericDifference,report:output},null,2));
});
