/* UI/transport ownership only. All simulation, morph evaluation and state codecs are C++. */
;(function(global){
  "use strict";
  const clone = value => JSON.parse(JSON.stringify(value));
  const morphIdentity = name => name.replace(/[A-Z]/g, value => value.toLowerCase());
  function morphNameIndex(names){
    if(!Array.isArray(names))throw new Error("Некорректный список морфов TRI.");
    const index=new Map();
    for(const name of names){
      if(typeof name!=="string"||!name)throw new Error("Некорректное имя морфа TRI.");
      const identity=morphIdentity(name);
      if(index.has(identity))throw new Error("Неоднозначные имена морфов: "+index.get(identity)+" / "+name);
      index.set(identity,name);
    }
    return index;
  }
  function previewValues(reply,preview,names){
    // Morphbench returns the complete active slider map, omitting zero entries.
    const values=reply?.values;
    if(!values||typeof values!=="object"||![Object.prototype,null].includes(Object.getPrototypeOf(values))||
       (Object.hasOwn(reply,"preview")&&reply.preview!==preview)||
       !Array.isArray(reply.names)||reply.names.length!==names.length||
       names.some((name,index)=>name!==reply.names[index])){
      throw new Error("Morphbench не подтвердил модель и имена морфов.");
    }
    const available=new Set(names);
    for(const [name,value] of Object.entries(values)){
      if(!available.has(name)||!Number.isFinite(value))throw new Error("Некорректный ответ Morphbench: "+name);
    }
    return values;
  }
  function verifyPreviewWrite(preview,names,reply,expected){
    const actual=previewValues(reply,preview,names);
    for(const name of names){
      const observed=Object.hasOwn(actual,name)?actual[name]:0;
      const requested=Object.hasOwn(expected,name)?expected[name]:0;
      if(observed!==requested)throw new Error("Morphbench не подтвердил значение морфа: "+name);
    }
  }
  class Kernel {
    constructor(module){this.module=module;}
    static async create(factory){return new Kernel(await factory({printErr: text=>console.error(text)}));}
    request(value){
      const bytes=new TextEncoder().encode(JSON.stringify(value));
      if(bytes.length>1048576) throw new Error("Запрос превышает 1 МиБ.");
      const m=this.module, pointer=m._malloc(bytes.length+1);
      if(!pointer) throw new Error("Недостаточно памяти WebAssembly.");
      try{
        m.HEAPU8.set(bytes,pointer);m.HEAPU8[pointer+bytes.length]=0;
        const response=m._lp_request(pointer,bytes.length), size=m._lp_response_size();
        if(!response||!Number.isInteger(size)||size>4194304) throw new Error("Некорректный ответ C++-ядра.");
        const result=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(m.HEAPU8.slice(response,response+size)));
        if(!result.ok) throw new Error(result.error||"C++ отклонил запрос.");
        return result;
      }finally{m._free(pointer);}
    }
  }
  class Simulation {
    constructor(kernel,config,profile){this.kernel=kernel;this.config=clone(config);this.profile=profile;this.trace=[];this.scenario={origin:{op:"initial",day:0},steps:[]};this.result=this.call("initial",{day:0});this.record("initial");}
    call(op,extra={}){return this.kernel.request({schema:1,op,config:this.config,profile:this.profile,state:this.result?.state,...extra});}
    describe(){return this.call("describe");}
    record(op,extra={},fromDay=this.result.day){
      const event={op,fromDay,toDay:this.result.day,day:this.result.day,conditions:Object.fromEntries(Object.entries(this.result.regions).map(([k,v])=>[k,v.condition]))};
      if(extra.activity!==undefined)event.activity=extra.activity;
      if(extra.units!==undefined)event.units=extra.units;
      if(extra.portions!==undefined)event.portions=extra.portions;
      if(extra.survival!==undefined)event.survival=clone(extra.survival);
      if(this.result.nutrition)event.nutrition=clone(this.result.nutrition);
      this.trace.push(event);if(this.trace.length>2048)this.trace.shift();
    }
    act(op,extra={}){
      if(op!=="initial"&&this.scenario.steps.length>=2048)throw new Error("Сценарий достиг 2048 шагов. Начните заново или сохраните отчёт.");
      const fromDay=this.result.day,candidate=this.call(op,extra);
      this.result=candidate;if(op==="initial"){this.trace=[];this.scenario={origin:{op:"initial",...clone(extra)},steps:[]};}else this.scenario.steps.push({op,...clone(extra)});this.record(op,extra,fromDay);return candidate;
    }
    reconfigured(config){
      const next=new Simulation(this.kernel,config,this.profile),origin=clone(this.scenario.origin);
      next.result=next.call(origin.op,origin);next.trace=[];next.scenario={origin,steps:[]};next.record(origin.op==="decode"?"import":"initial");
      for(const step of this.scenario.steps){const {op,...extra}=step;next.act(op,extra);}
      return next;
    }
    setProfile(profile){const survival=this.scenario.steps.at(-1)?.survival||this.scenario.origin.survival;const candidate=this.call("evaluate",{profile,...(survival?{survival}:{} )});this.profile=profile;this.result=candidate;this.record("profile");}
    import(data){
      const config=clone(data.config||data),profile=data.profile||this.profile;
      const candidate=this.kernel.request({schema:1,op:data.state?"decode":"initial",config,profile,...(data.state?{state:data.state}:{day:0})});
      let scenario=data.scenario?clone(data.scenario):{origin:data.state?{op:"decode",state:candidate.state.slice()}:{op:"initial",day:0},steps:[]};
      const originKeys=["op","day","state","survival"],stepKeys=["op","day","activity","units","portions","survival"];
      if(!scenario.origin||!["initial","decode"].includes(scenario.origin.op)||Object.keys(scenario.origin).some(key=>!originKeys.includes(key))||!Array.isArray(scenario.steps)||scenario.steps.length>2048||scenario.steps.some(step=>!step||!["activity","advance","feed"].includes(step.op)||Object.keys(step).some(key=>!stepKeys.includes(key)))||data.scenario&&!data.state)throw new Error("Некорректный сохранённый сценарий.");
      const checked=new Simulation(this.kernel,config,profile);checked.scenario=scenario;const replay=checked.reconfigured(config);
      if(data.state&&JSON.stringify(replay.result.state)!==JSON.stringify(candidate.state))throw new Error("Сценарий не соответствует сохранённому состоянию.");
      this.config=config;this.profile=profile;this.result=data.scenario?replay.result:candidate;this.scenario=scenario;this.trace=[];this.record("import");
    }
    snapshot(source){return {schema:1,kind:"living-physique-workbench",source,config:clone(this.config),profile:this.profile,state:this.result.state.slice(),result:clone(this.result),trace:clone(this.trace),scenario:clone(this.scenario)};}
  }
  class PreviewPair {
    constructor(sdk,capabilities=[]){
      this.batch=capabilities.includes("previews.morphs.batch");
      this.inputRevision=0;
      this.sdk=sdk;this.handles=[];this.names=[];this.epoch=0;this.queue=Promise.resolve();this.applied=null;this.resource=null;}
    serialize(operation){const next=this.queue.then(operation);this.queue=next.catch(()=>{});return next;}
    async closeOwned(){
      const failed=[];
      for(const preview of this.handles){try{await this.sdk.request("previews.close",{preview});}catch(error){failed.push(preview);}}
      this.handles=failed;this.names=[];this.applied=null;this.resource=null;
      if(failed.length)throw new Error("Не удалось закрыть принадлежащие плагину модели. Повторите закрытие.");
    }
    close(){++this.epoch;return this.serialize(()=>this.closeOwned());}
    open(name,morphNames){
      const epoch=++this.epoch;
      return this.serialize(async()=>{
        await this.closeOwned();
        try{
          for(let i=0;i<2;i++){
            const created=await this.sdk.request("previews.create",{name});
            if(typeof created?.preview!=="string"||!created.preview.trim()||this.handles.includes(created.preview)){
              throw new Error("Morphbench не выдал отдельный идентификатор модели.");
            }
            this.handles.push(created.preview);
            if(epoch!==this.epoch)throw new Error("Открытие отменено.");
            const vector=await this.sdk.request("previews.morphs.get",{preview:created.preview});
            const available=morphNameIndex(vector.names);
            morphNameIndex(morphNames);
            const missing=morphNames.filter(value=>!available.has(morphIdentity(value)));
            if(missing.length)throw new Error("В выбранной TRI нет морфов: "+missing.join(", "));
            this.names.push(vector.names.slice());
          }
          await this.sdk.request("previews.link",{previews:this.handles.slice(),properties:["orientation"]});
          if(epoch!==this.epoch)throw new Error("Открытие отменено.");
          this.resource=name;
          return this.handles.slice();
        }catch(error){try{await this.closeOwned();}catch(cleanup){throw new Error(error.message+" "+cleanup.message);}throw error;}
      });
    }
    validateNames(morphNames){
      if(this.handles.length!==2||this.names.length!==2)throw new Error("Откройте пару моделей.");
      const available=this.names.map(morphNameIndex);
      morphNameIndex(morphNames);
      const missing=morphNames.filter(name=>available.some(names=>!names.has(morphIdentity(name))));
      if(missing.length)throw new Error("В выбранной TRI нет морфов: "+missing.join(", "));
      return available[1];
    }
    async writePair(reference,result,epoch){
      const inputRevision=++this.inputRevision;
      const updates=[reference,result].map((values,i)=>({preview:this.handles[i],values}));
      const reply=await this.sdk.request("previews.morphs.batch",{inputRevision,updates});
      if(epoch!==this.epoch)throw new Error("Модель была закрыта во время применения.");
      if(reply?.revision!==inputRevision||!Array.isArray(reply.updates)||reply.updates.length!==2)
        throw new Error("Morphbench не подтвердил ревизию пары.");
      for(const [i,{preview,values}] of updates.entries()){
        const confirmed=reply.updates[i];
        if(confirmed?.preview!==preview)throw new Error("Morphbench не подтвердил порядок моделей.");
        verifyPreviewWrite(preview,this.names[i],confirmed,values);
      }
    }
    apply(values,isCurrent=()=>true){
      const epoch=this.epoch,detached=clone(values);
      return this.serialize(async()=>{
        if(!isCurrent())return false;
        if(epoch!==this.epoch||this.handles.length!==2||this.names.length!==2)throw new Error("Откройте пару моделей.");
        const available=this.validateNames(Object.keys(detached)),resolved=Object.create(null);
        for(const [name,value] of Object.entries(detached)){
          if(!Number.isFinite(value))throw new Error("Некорректный морф: "+name);
          resolved[available.get(morphIdentity(name))]=value;
        }
        // The host patches sliders. Clear outputs removed from the applied profile.
        for(const name of Object.keys(this.applied||{})){
          const actual=available.get(morphIdentity(name));
          if(!Object.hasOwn(resolved,actual))resolved[actual]=0;
        }
        const preview=this.handles[1],names=this.names[1];
        try{
          const snapshot=await this.sdk.request("previews.morphs.get",{preview});
          if(epoch!==this.epoch)throw new Error("Модель была закрыта во время применения.");
          if(!isCurrent())return false;
          const before={...previewValues(snapshot,preview,names)};
          // Batch replaces both complete maps. Preserve unrelated sliders on each side.
          if(this.batch){
            const left=this.handles[0];
            const baseline=await this.sdk.request("previews.morphs.get",{preview:left});
            if(epoch!==this.epoch)throw new Error("Модель была закрыта во время чтения.");
            if(!isCurrent())return false;
            const reference={...previewValues(baseline,left,this.names[0])};
            await this.writePair(reference,{...before,...resolved},epoch);
            if(!isCurrent()){
              await this.writePair(reference,before,epoch);
              return false;
            }
          }else{
            const reply=await this.sdk.request("previews.morphs.set",{preview,values:resolved});
            if(epoch!==this.epoch)throw new Error("Модель была закрыта во время применения.");
            verifyPreviewWrite(preview,names,reply,{...before,...resolved});
            if(!isCurrent()){
              // Keep the last confirmed form while the editor validates its newer draft.
              const previous=Object.create(null);
              for(const name of Object.keys(resolved))previous[name]=Object.hasOwn(before,name)?before[name]:0;
              const restored=await this.sdk.request("previews.morphs.set",{preview,values:previous});
              if(epoch!==this.epoch)throw new Error("Модель была закрыта во время применения.");
              verifyPreviewWrite(preview,names,restored,before);
              return false;
            }
          }
        }catch(error){this.applied=null;try{await this.closeOwned();}catch(cleanup){throw new Error(error.message+" "+cleanup.message);}throw error;}
        this.applied=detached;
        return true;
      });
    }
    frame(options={}){
      const epoch=this.epoch;
      return this.serialize(async()=>{
        if(epoch!==this.epoch||this.handles.length!==2)throw new Error("Откройте пару моделей.");
        const referenceView=(await this.sdk.request("previews.view.get",{preview:this.handles[0]})).state;
        const yaw=options.yaw??referenceView.yaw,pitch=options.pitch??referenceView.pitch,zoom=options.zoom??referenceView.zoom,pan=options.pan??referenceView.pan;
        if(referenceView.focus||referenceView.colliders)throw new Error("Для выравнивания отключите фокус и коллизии в предпросмотре.");
        const frames=[];
        for(const preview of this.handles){
          const view=(await this.sdk.request("previews.view.get",{preview})).state;
          if(view.focus||view.colliders)throw new Error("Для выравнивания отключите фокус и коллизии в предпросмотре.");
          const scene=await this.sdk.request("previews.scene.get",{preview}),shapes=[];
          for(const shape of scene.shapes)shapes.push({...await this.sdk.request("previews.geometry",{preview,shape:shape.name}),visible:shape.visible});
          frames.push(global.LivingPhysiqueFraming.geometryFrame(shapes,yaw,pitch));
        }
        for(let i=0;i<this.handles.length;i++){
          if(epoch!==this.epoch)throw new Error("Модель закрыта во время выравнивания.");
          await this.sdk.request("previews.view.set",{preview:this.handles[i],yaw,pitch,...global.LivingPhysiqueFraming.normalizedCamera(frames[i],frames[0],zoom,pan)});
        }
        return {reference:frames[0],yaw,pitch,zoom,pan:pan.slice()};
      });
    }
    measure(){
      const epoch=this.epoch;
      return this.serialize(async()=>{
        if(this.handles.length!==2||!this.applied)throw new Error("Сначала примените форму к модели.");
        const preview=this.handles[1],before=await this.sdk.request("previews.morphs.get",{preview});
        const scene=await this.sdk.request("previews.scene.get",{preview}),shapes=[];
        for(const shape of scene.shapes){
          const geometry=await this.sdk.request("previews.geometry",{preview,shape:shape.name});
          const current=geometry.vertices,base=geometry.baseVertices;
          if(!Array.isArray(current)||!Array.isArray(base)||current.length!==base.length||current.length%3)throw new Error("Геометрия не содержит сравнимых вершин.");
          let max=0,sum=0,changed=0;
          for(let i=0;i<current.length;i+=3){
            let squared=0;
            for(let j=0;j<3;j++){
              if(!Number.isFinite(current[i+j])||!Number.isFinite(base[i+j]))throw new Error("Некорректная геометрия.");
              squared+=(current[i+j]-base[i+j])**2;
            }
            if(!Number.isFinite(squared))throw new Error("Некорректная геометрия.");
            if(squared>1e-16)changed++;max=Math.max(max,Math.sqrt(squared));sum+=squared;
          }
          const vertices=current.length/3;
          shapes.push({name:shape.name,vertices,changed,maxDisplacement:max,rmsDisplacement:vertices?Math.sqrt(sum/vertices):0});
        }
        const after=await this.sdk.request("previews.morphs.get",{preview});
        if(epoch!==this.epoch||JSON.stringify(before.values)!==JSON.stringify(after.values))throw new Error("Модель изменилась во время измерения. Повторите.");
        return {resource:this.resource,epoch,space:"model",units:"game units",method:"Morphbench browser TRI current minus NIF rest; quantized deltas",morphs:after.values,shapes};
      });
    }
  }
  const api={Kernel,Simulation,PreviewPair};global.LivingPhysiqueWorkbench=api;
  if(typeof module==="object"&&module.exports)module.exports=api;
})(globalThis);
