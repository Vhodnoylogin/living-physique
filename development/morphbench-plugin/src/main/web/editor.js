/* Configuration transport and persistent form controls. C++ validates every draft. */
;(function(global){
  "use strict";
  const copy=value=>JSON.parse(JSON.stringify(value));
  const identity=name=>name.replace(/[A-Z]/g,ch=>ch.toLowerCase());
  function output(profile,name){
    const row=(profile.schema===2?profile.outputs:profile.morphs).find(item=>identity(item.name)===identity(name));
    if(!row)throw new Error("Unknown profile output: "+name);
    return row;
  }
  function coefficient(profile,name,layer,branch,input,value){
    if(profile.schema!==2){
      const row=output(profile,name);
      if(layer==="nutrition")row[branch==="above"?"nutritionAbove":"nutritionBelow"]=value;
      else{row[branch]??={};row[branch][input]=value;}
      return;
    }
    const rows=profile.matrices[layer].rows;
    let row=rows.find(item=>identity(item.output)===identity(name));
    if(!row){if(value===0)return;row={output:output(profile,name).name};rows.push(row);}
    row[branch]??={};
    if(value===0)delete row[branch][input];else row[branch][input]=value;
  }
  function sparse(profile){
    if(profile.schema!==2)return;
    for(const layer of ["athletic","nutrition"]){
      const rows=profile.matrices[layer].rows;
      for(const row of rows)for(const branch of ["above","below"]){
        if(row[branch])for(const name of Object.keys(row[branch]))if(row[branch][name]===0)delete row[branch][name];
        if(row[branch]&&!Object.keys(row[branch]).length)delete row[branch];
      }
      profile.matrices[layer].rows=rows.filter(row=>row.above||row.below||Object.hasOwn(row,"response"));
    }
  }
  class ConfigEditor{
    constructor(options){this.options=options;this.bindings=[];this.revision=0;this.queue=Promise.resolve();this.timer=null;this.valid=true;}
    input(parent,key,label,value,set,options={}){
      const input=document.createElement("input");input.type=options.text?"text":"number";input.value=String(value);input.dataset.setting=key;input.setAttribute("aria-label",label);input.className="config-input";input.step="any";
      if(options.min!==undefined)input.min=options.min;if(options.max!==undefined)input.max=options.max;
      const wrap=document.createElement("label");wrap.className="editor-cell";if(options.caption){const caption=document.createElement("span");caption.textContent=options.caption;wrap.append(caption);}wrap.append(input);parent.append(wrap);
      this.bindings.push({input,set,text:options.text});input.addEventListener("input",()=>this.schedule());return input;
    }
    mount(simulation,descriptor,labels,activities,unitsLabels){
      clearTimeout(this.timer);++this.revision;this.settledRevision=this.revision;this.bindings=[];this.valid=true;
      const $=id=>document.getElementById(id),order=descriptor.regionOrder,profileIndex=simulation.config.profiles.findIndex(p=>p.id===simulation.profile);
      const supportedProfiles=simulation.config.profiles.filter(profile=>profile.supported);
      for(const field of ["maleProfile","femaleProfile"]){
        const select=$(field);
        select.replaceChildren(...supportedProfiles.map(profile=>new Option(profile.id.toUpperCase(),profile.id)));
        select.value=simulation.config.settings[field];
        this.bindings.push({input:select,text:true,set:(config,value)=>{config.settings[field]=value;}});
        select.onchange=()=>this.schedule();
      }
      const cell=(row,heading=false)=>{const td=document.createElement(heading?"th":"td");if(heading)td.scope="row";row.append(td);return td;};
      const head=(target,titles)=>{const row=document.createElement("tr");for(const title of titles){const th=document.createElement("th");th.scope="col";th.textContent=title;row.append(th);}$(target).replaceChildren(row);};
      head("activityHead",["Действие / единица","Масштаб","Расход питания / ед.",...order.map(name=>labels[name]||name)]);
      $("activityMatrix").replaceChildren();
      for(const rule of descriptor.activityMatrix.rows){
        const row=document.createElement("tr");row.dataset.activity=rule.activity;cell(row,true).textContent=(Object.hasOwn(activities,rule.activity)?activities[rule.activity]:rule.activity)+" / "+(unitsLabels[rule.unit]||"единица");
        this.input(cell(row),"activity."+rule.activity+".scale",rule.activity+" — масштаб",rule.scale,(config,value)=>{config.settings.activities[rule.activity].scale=value;},{min:0,max:100});
        this.input(cell(row),"activity."+rule.activity+".energyPerUnit",rule.activity+" — расход порций за единицу",rule.energyPerUnit||0,(config,value)=>{config.settings.activities[rule.activity].energyPerUnit=value;},{min:0,max:1000});
        order.forEach((name,index)=>{const td=cell(row);this.input(td,"activity."+rule.activity+"."+name,rule.activity+" → "+labels[name]+" — вес",rule.weights[index],(config,value)=>{config.settings.activities[rule.activity].regions[name]=value;},{min:0,max:1});const out=document.createElement("small");out.dataset.perUnit=rule.activity+"."+name;out.textContent=rule.perUnit[index]+" / ед.";td.append(out);});
        $("activityMatrix").append(row);
      }
      head("morphHead",["Морф",...order.map(name=>labels[name]||name),"Питание + / −","Минимум / максимум"]);
      $("morphMatrix").replaceChildren();
      descriptor.morphMatrix.rows.forEach(rule=>{
        const row=document.createElement("tr");row.dataset.morph=rule.name;cell(row,true).textContent=rule.name;
        const edit=(td,key,label,value,set,caption)=>this.input(td,key,label,value,(config,value)=>set(config.profiles[profileIndex],value),{caption});
        order.forEach((name,index)=>{const td=cell(row);for(const branch of ["above","below"])edit(td,"morph."+rule.name+"."+branch+"."+name,rule.name+" — "+labels[name]+" — "+(branch==="above"?"развитие +1":"потеря −1"),rule[branch][index],(profile,value)=>coefficient(profile,rule.name,"athletic",branch,name,value),branch==="above"?"+1":"−1");});
        const nutrition=cell(row);for(const [branch,caption] of [["nutritionAbove","+1"],["nutritionBelow","−1"]])edit(nutrition,"morph."+rule.name+"."+branch,rule.name+" — питание "+caption,rule[branch]||0,(profile,value)=>coefficient(profile,rule.name,"nutrition",branch==="nutritionAbove"?"above":"below","reserve",value),caption);
        const bounds=cell(row);for(const [branch,caption] of [["minimum","min"],["maximum","max"]])edit(bounds,"morph."+rule.name+"."+branch,rule.name+" — "+caption,rule[branch],(profile,value)=>{output(profile,rule.name)[branch]=value;},caption);
        $("morphMatrix").append(row);
      });
      $("rules").replaceChildren();order.forEach((name,index)=>{const row=document.createElement("tr");cell(row,true).textContent=labels[name];for(const key of ["gain","decay"])this.input(cell(row),"rules."+key+"."+name,labels[name]+" — "+key,descriptor.rules[key][index],(config,value)=>{config.settings.rules[key][name]=value;},{min:0});$("rules").append(row);});
      $("globalRules").replaceChildren();for(const [key,label] of [["graceDays","Сохранение формы, игровых суток"],["dailyLimit","Дневной лимит нагрузки / область"]])this.input($("globalRules"),"rules."+key,label,descriptor.rules[key],(config,value)=>{config.settings.rules[key]=value;},{min:0,caption:label});
      const nutrition=descriptor.nutrition;$("nutritionMode").value=nutrition.mode;
      $("nutritionRules").replaceChildren();for(const [key,label] of [["basalPerDay","Базовый расход / день"],["reserveDays","Дней до предела запаса"],["foodPortion","Питательность одной порции"],["maxMeal","Максимум порций за приём"]])this.input($("nutritionRules"),"nutrition."+key,label,nutrition[key],(config,value)=>{config.settings.nutrition??=copy(nutrition);config.settings.nutrition[key]=value;},{min:0,caption:label});
      this.updateDerived(descriptor);this.message("Настройки проверены C++-ядром.");
    }
    updateDerived(descriptor){
      const outputs=new Map([...document.querySelectorAll("[data-per-unit]")].map(out=>[out.dataset.perUnit,out]));
      for(const rule of descriptor.activityMatrix.rows)rule.perUnit.forEach((value,index)=>{const out=outputs.get(rule.activity+'.'+descriptor.regionOrder[index]);if(out)out.textContent=Number(value.toPrecision(6))+" / ед.";});
      document.getElementById("rulesSummary").textContent="Дневной лимит: "+descriptor.rules.dailyLimit+" нагрузки на область. Сохранение формы: "+descriptor.rules.graceDays+" игровых суток.";
    }
    message(text,error=false){const node=document.getElementById("editorStatus");node.textContent=text;node.classList.toggle("error",error);node.dataset.valid=String(!error);}
    draft(){const config=copy(this.options.simulation().config);for(const binding of this.bindings){const raw=binding.input.value,value=binding.text?raw:Number(raw);if(!binding.text&&(!raw.trim()||!Number.isFinite(value)))throw new Error("Введите конечное число: "+binding.input.getAttribute("aria-label"));binding.set(config,value);}for(const profile of config.profiles)sparse(profile);config.settings.nutrition.mode=document.getElementById("nutritionMode").value;return config;}
    schedule(){++this.revision;clearTimeout(this.timer);this.message("Проверка и пересчёт сценария…");this.timer=setTimeout(()=>this.enqueue(),180);}
    enqueue(){
      clearTimeout(this.timer);if(this.running||this.revision===this.settledRevision)return this.queue;
      this.running=true;
      this.queue=(async()=>{
        try{
          while(this.revision!==this.settledRevision){
            const revision=this.revision;
            try{
              const config=this.draft();await this.options.validate(config,()=>revision===this.revision);
              if(revision!==this.revision)continue;
              this.valid=true;this.settledRevision=revision;this.updateDerived(this.options.simulation().describe());this.message("Изменения проверены C++ и применены. Сценарий пересчитан с начала; часы не идут.");
            }catch(error){
              if(revision!==this.revision)continue;
              this.valid=!!error.configurationAccepted;this.settledRevision=revision;this.message(error.configurationAccepted?"Настройки проверены и сохранены, но предпросмотр недоступен: "+error.message:error.message+" Сохранены последние проверенные настройки и форма.",true);
            }
          }
        }finally{this.running=false;}
      })();
      return this.queue;
    }
    async flush(){await this.enqueue();await this.queue;return this.valid;}
  }
  global.LivingPhysiqueEditor={ConfigEditor};if(typeof module==="object"&&module.exports)module.exports={ConfigEditor};
})(globalThis);
