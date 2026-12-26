;(async function(){
  "use strict";
  const $=id=>document.getElementById(id),api=globalThis.LivingPhysiqueWorkbench,catalog=globalThis.LivingPhysiqueCatalog;
  const labels={arms:"Руки",shoulders:"Плечи",chest:"Грудь",core:"Корпус",back:"Спина",legs:"Ноги"};
  const activities={walk:"Ходьба",run:"Бег",sprint:"Спринт",swim:"Плавание",sneak:"Скрытность",melee:"Удары",powerAttack:"Силовые удары",archery:"Стрельба",block:"Блокирование",smithing:"Кузница (API)"};
  const unitsLabels={realSeconds:"реальных секунд",events:"событий",integrationEvents:"событий API"};
  const nutritionLabels={off:"выключен",standalone:"порции стенда",survival:"Survival Mode",unavailable:"Survival Mode недоступен"};
  const scenarioApi=globalThis.LivingPhysiqueSequence;
  let simulation,calibration,pair,host,descriptor,editor,busy=false,measurement=null,actionGate=Promise.resolve(),releaseGate=null,validatedScenario=null,previewMode="calibration";
  let sequenceForm,sequenceDefinition=null,sequenceSimulation=null;
  function status(text,error=false){$("status").textContent=text;$("status").classList.toggle("error",error);}
  function option(select,value,text){const item=document.createElement("option");item.value=value;item.textContent=text;select.append(item);}
  function activityName(name){return Object.hasOwn(activities,name)?activities[name]:name;}
  function activityOptions(select,names,preferred,fallback){
    select.replaceChildren();
    for(const name of names)option(select,name,activityName(name));
    select.value=names.includes(preferred)?preferred:names.includes(fallback)?fallback:names[0]??"";
  }
  function cell(row,text,heading=false){const item=document.createElement(heading?"th":"td");item.textContent=text;if(heading)item.scope="row";row.append(item);return item;}
  function signed(value,digits=4){return(value>=0?"+":"")+value.toFixed(digits);}
  function coefficient(value){return value===0?"—":Number(value.toPrecision(5)).toString();}
  function activityRow(name){return descriptor.activityMatrix.rows.find(row=>row.activity===name);}
  function activityText(name,units){return activityName(name)+" · "+units+" "+(unitsLabels[activityRow(name)?.unit]||"единиц");}
  function renderForecast(){
    const activity=$("activity").value,row=activityRow(activity),unit=row?.unit;
    $("unitsLabel").textContent=unit==="realSeconds"?"Реальных секунд":unit==="integrationEvents"?"Событий API":"Событий";
    $("activityNote").textContent=unit==="realSeconds"?"Количество — длительность движения в реальных секундах, как при сборе нагрузки в игре. Часы стенда остаются на текущем игровом дне.":unit==="integrationEvents"?"Активность учитывается через интеграционный API. Для кузницы автоматического определения работы у станка пока нет.":"Количество — число зарегистрированных боевых событий. Одно событие учитывается на текущем игровом дне.";
    for(const item of $("activityMatrix").children)item.classList.toggle("selected",item.dataset.activity===activity);
    $("forecast").replaceChildren();
    try{
      const units=number("units",Number.MIN_VALUE,10000),candidate=simulation.call("activity",{day:simulation.result.day,activity,units,survival:survivalSample()}),effects=candidate.effects;
      if(!effects)throw new Error("Ядро не вернуло подробности нагрузки.");
      $("forecastSummary").textContent=activityText(activity,units)+". Расчёт на игровом дне "+simulation.result.day.toFixed(3)+"; часы не переводятся.";
      $("forecastNutrition").textContent=effects.nutrition?"Расход питания: "+Number(effects.nutrition.energyPortions||0).toFixed(4)+" порций. Запас: "+signed(effects.nutrition.before)+" → "+signed(effects.nutrition.after)+"; изменение "+signed(effects.nutrition.delta)+" ("+candidate.nutrition.source+").":"";
      for(const name of descriptor.regionOrder){
        const value=effects.regions[name],item=document.createElement("tr");cell(item,labels[name]||name,true);cell(item,value.requestedLoad.toFixed(4));cell(item,value.acceptedLoad.toFixed(4));cell(item,value.cappedLoad.toFixed(4));cell(item,value.remainingDailyLoad.toFixed(4));cell(item,signed(value.trainingDelta));
        if(value.acceptedLoad>0)item.className="contributes";$("forecast").append(item);
      }
    }catch(error){$("forecastSummary").textContent=error.message;$("forecastNutrition").textContent="";}
  }
  function renderEffects(){
    const current=previewMode==="sequence"?sequenceSimulation:simulation;
    $("effects").replaceChildren();const effects=current.result.effects;
    if(effects){
      const action=effects.activity?activityText(effects.activity,effects.units):current.trace.at(-1)?.op==="feed"?"Питание":"Бездействие";
      $("effectSummary").textContent=action+". День "+effects.fromDay.toFixed(3)+" → "+effects.toDay.toFixed(3)+"; прошло "+effects.elapsedDays.toFixed(3)+" игровых суток.";
      if(effects.nutrition)$("effectSummary").textContent+=" Запас питания: "+signed(effects.nutrition.before)+" → "+signed(effects.nutrition.after)+"; расход активности "+Number(effects.nutrition.energyPortions||0).toFixed(4)+" порций.";
      for(const name of descriptor.regionOrder){const value=effects.regions[name],row=document.createElement("tr");cell(row,labels[name]||name,true);cell(row,signed(value.before)+" → "+signed(value.after));cell(row,signed(value.decayDelta));cell(row,signed(value.trainingDelta));$("effects").append(row);}
    }else $("effectSummary").textContent="Для исходной формы, смены профиля и загрузки состояние показано без нового действия.";
    $("timeline").replaceChildren();$("timeline").start=current.trace.length;
    for(const event of current.trace.slice(-20).reverse()){
      const item=document.createElement("li"),label=event.op==="activity"?activityText(event.activity,event.units):event.op==="feed"?"Питание · "+event.portions+" порций":({initial:"Исходная форма",advance:"Пропуск времени",profile:"Смена профиля",import:"Загрузка состояния"}[event.op]||event.op);
      item.textContent="День "+(event.fromDay??event.day).toFixed(3)+" → "+event.day.toFixed(3)+": "+label;$("timeline").append(item);
    }
  }
  function populate(){
    descriptor=simulation.describe();
    sequenceForm.setActivities(descriptor.activityMatrix.rows);
    $("profile").replaceChildren();
    for(const p of simulation.config.profiles){option($("profile"),p.id,p.id.toUpperCase()+(p.supported?"":" — нет морфов"));$("profile").lastChild.disabled=!p.supported;}
    $("profile").value=simulation.profile;
    const names=Object.keys(simulation.config.settings.activities);
    activityOptions($("activity"),names,$("activity").value,"run");
    restoreScenario(validatedScenario);
    editor.mount(simulation,descriptor,labels,activities,unitsLabels);
    $("exportProfile").replaceChildren();for(const p of simulation.config.profiles)option($("exportProfile"),p.id,p.id.toUpperCase());$("exportProfile").value=simulation.profile;
  }
  function render(){
    $("clock").textContent="Игровой день "+simulation.result.day.toFixed(3)+" · ручные часы";
    const displayed=displaySimulation();
    $("previewMode").querySelector('option[value="sequence"]').disabled=!sequenceSimulation;
    $("previewSource").textContent=previewMode==="calibration"?"Показан проверочный сценарий: "+validatedScenario.days+" дней активности + "+validatedScenario.rest+" дней бездействия. Ручные часы и история ниже сохраняются отдельно.":previewMode==="sequence"?"Показана рассчитанная последовательность. Изменение настроек повторяет её от исходной формы.":"Показан ваш сценарий на дне "+simulation.result.day.toFixed(3)+". Изменение настроек повторяет его сохранённые шаги от исходного состояния.";
    const sequenceResult=sequenceSimulation?.result;
    $("sequenceResult").textContent=sequenceResult?"Последний расчёт. Шагов: "+sequenceDefinition.steps.length+". Прошло игровых минут: "+coefficient(sequenceResult.day*1440)+". Запас: "+signed(sequenceResult.nutrition.reserve)+". Источник питания: "+nutritionLabels[sequenceResult.nutrition.source]+".":"";
    $("regions").replaceChildren();
    for(const [name,value] of Object.entries(displayed.result.regions)){
      const row=document.createElement("div");row.className="region";
      const title=document.createElement("span");title.textContent=labels[name]||name;
      const track=document.createElement("div");track.className="track";
      const marker=document.createElement("span");marker.className="marker";marker.style.left=((value.condition+1)*50)+"%";track.append(marker);
      const number=document.createElement("span");number.textContent=(value.condition>=0?"+":"")+value.condition.toFixed(4);
      const quota=document.createElement("small");quota.textContent="Нагрузка за день: "+value.dailyLoad.toFixed(3)+"; последний раз: день "+value.lastActiveDay.toFixed(2);
      row.append(title,track,number,quota);$("regions").append(row);
    }
    $("morphs").replaceChildren();
    for(const [name,value] of Object.entries(displayed.result.morphs)){
      const row=document.createElement("tr"),key=document.createElement("td"),number=document.createElement("td");
      key.textContent=name;number.textContent=value.toFixed(7);row.append(key,number);$("morphs").append(row);
    }
    $("previewStatus").textContent=pair?.handles.length===2?"Слева — исходное тело; справа — изменённое. Вращение связано.":"Модели ещё не открыты. Слева будет исходная форма, справа — результат.";
    const nutrition=displayed.result.nutrition;$("nutritionState").textContent=nutrition?"Запас питания: "+signed(nutrition.reserve)+" · источник: "+(nutritionLabels[nutrition.source]||nutrition.source):"Питание недоступно в этом ядре.";
    renderForecast();renderEffects();
  }
  function invalidateMeasurement(){measurement=null;$("measurement").textContent="Форма изменилась: измерьте геометрию заново.";}
  function displaySimulation(){return previewMode==="calibration"?calibration:previewMode==="sequence"?sequenceSimulation:simulation;}
  function replaySequence(config,profile,definition=sequenceDefinition){
    return definition?scenarioApi.replay(simulation.kernel,config,profile,definition):null;
  }
  async function apply(isCurrent=()=>true){
    const displayed=displaySimulation();
    pair.validateNames(displayed.describe().morphMatrix.rows.map(row=>row.name));
    const applied=await pair.apply(displayed.result.morphs,isCurrent);
    if(applied&&isCurrent())await pair.frame();
    if(!applied&&!pair.handles.length){
      $("previewStatus").textContent="Настройки изменились во время записи. Откройте обе модели заново.";
    }
  }
  async function sync(){render();invalidateMeasurement();if($("live").checked&&pair.handles.length===2)await apply();}
  function number(id,min,max){const value=Number($(id).value);if(!$(id).value||!Number.isFinite(value)||value<min||value>max)throw new Error("Допустимый диапазон "+min+"…"+max+".");return value;}
  function readScenario(){
    const days=number("scenarioDays",0,365),rest=number("scenarioRest",0,3650),units=number("scenarioUnits",Number.MIN_VALUE,10000),food=number("scenarioFood",0,10000);
    if(!Number.isInteger(days))throw new Error("В проверочном сценарии нужны целые дни тренировок.");
    if(days>0&&!$("scenarioActivity").value)throw new Error("Выберите действие проверочного сценария.");
    return normalizeScenario({activity:$("scenarioActivity").value,days,rest,units,food,survival:survivalSample()});
  }
  function survivalSample(){const mode=$("survivalSample").value;return {available:mode==="manual",enabled:mode!=="none",hunger:number("survivalHunger",0,1),wellFedThreshold:number("survivalThreshold",0,.999999)};}
  function normalizeScenario(value){
    if(!value||typeof value.activity!=="string"||!Number.isInteger(value.days)||value.days<0||value.days>365||!Number.isFinite(value.rest)||value.rest<0||value.rest>3650||!Number.isFinite(value.units)||value.units<=0||value.units>10000||!Number.isFinite(value.food)||value.food<0||value.food>10000)throw new Error("Некорректный проверочный сценарий в отчёте.");
    return {activity:value.activity,days:value.days,rest:value.rest,units:value.units,food:value.food,survival:value.survival||{available:false,enabled:false,hunger:0,wellFedThreshold:.2}};
  }
  function restoreScenario(scenario){
    activityOptions($("scenarioActivity"),Object.keys(simulation.config.settings.activities),scenario.activity,"swim");
    for(const [id,key] of [["scenarioDays","days"],["scenarioRest","rest"],["scenarioUnits","units"],["scenarioFood","food"]])$(id).value=scenario[key];
    const sample=scenario.survival;$("survivalSample").value=sample.enabled?(sample.available?"manual":"missing"):"none";$("survivalHunger").value=sample.hunger;$("survivalThreshold").value=sample.wellFedThreshold??.2;
  }
  function makeCalibration(config,scenario=readScenario(),profile=simulation.profile){
    scenario=normalizeScenario(scenario);const candidate=new api.Simulation(simulation.kernel,config,profile);candidate.act("initial",{day:0,survival:scenario.survival});
    for(let day=1;day<=scenario.days;day++){
      candidate.act("activity",{day,activity:scenario.activity,units:scenario.units,survival:scenario.survival});
      if(scenario.food>0&&["standalone","survival"].includes(candidate.result.nutrition?.source))candidate.act("feed",{day,portions:scenario.food,survival:scenario.survival});
    }
    if(scenario.rest>0)candidate.act("advance",{day:candidate.result.day+scenario.rest,survival:scenario.survival});
    return candidate;
  }
  function importSimulation(data){
    if(!data||typeof data!=="object"||Array.isArray(data))throw new Error("Нужен объект JSON с настройками, профилем или отчётом.");
    if(Object.hasOwn(data,"rules")&&Object.hasOwn(data,"activities")){
      return simulation.reconfigured({...simulation.config,settings:data});
    }
    if(typeof data.id==="string"&&(Object.hasOwn(data,"morphs")||Object.hasOwn(data,"outputs"))){
      const profiles=simulation.config.profiles.slice(),index=profiles.findIndex(profile=>profile.id===data.id);
      if(index<0)profiles.push(data);else profiles[index]=data;
      return simulation.reconfigured({...simulation.config,profiles});
    }
    const candidate=new api.Simulation(simulation.kernel,simulation.config,simulation.profile);
    candidate.import(data);
    return candidate;
  }
  function importScenario(data,config){
    const names=Object.keys(config.settings.activities),activity=validatedScenario.activity;
    if(data.previewScenario)return normalizeScenario(data.previewScenario);
    if(names.includes(activity))return validatedScenario;
    return {...validatedScenario,activity:names.includes("swim")?"swim":names[0]??"",days:names.length?validatedScenario.days:0};
  }
  async function prepareNative(filename,value){
    // Validate the complete configuration again before preparing native files.
    simulation.describe();const text=JSON.stringify(value,null,2);$("report").value=text;$("report").closest("details").open=true;
    if(!host.capabilities.includes("exports.prepare"))throw new Error("Хост не поддерживает сохранение файлов; скопируйте JSON ниже.");
    await MorphbenchAddon.request("exports.prepare",{filename,format:"json",text});
  }
  async function action(fn,message="Готово."){
    if(busy)return;busy=true;const controls=[...document.querySelectorAll("button,select,input")].filter(c=>!c.classList.contains("config-input")&&!c.closest("#configuration"));for(const c of controls)c.disabled=true;
    status("Выполняется…");
    try{await editor.flush();actionGate=new Promise(resolve=>{releaseGate=resolve;});await fn();render();status(message);}catch(error){console.error(error);status(error.message,true);if(simulation)render();}
    finally{releaseGate?.();releaseGate=null;busy=false;for(const c of controls)c.disabled=false;for(const o of $("profile").options)o.disabled=!simulation.config.profiles.find(p=>p.id===o.value).supported;}
  }
  function bind(id,fn,message){$(id).addEventListener("click",()=>action(fn,message));}
  try{
    const kernel=await api.Kernel.create(globalThis.LivingPhysiqueModule);
    activityOptions($("scenarioActivity"),Object.keys(catalog.settings.activities),"swim","swim");
    simulation=new api.Simulation(kernel,{settings:catalog.settings,profiles:catalog.profiles},"himbo");
    sequenceForm=new scenarioApi.SequenceForm($("sequenceRows"),$("sequenceStatus"),activityName);
    editor=new LivingPhysiqueEditor.ConfigEditor({simulation:()=>simulation,validate:async(config,isCurrent)=>{
      await actionGate;if(!isCurrent())return;
      const scenario=readScenario(),candidate=simulation.reconfigured(config),nextCalibration=makeCalibration(config,scenario),nextSequence=replaySequence(config,candidate.profile);
      const nextMode=$("previewMode").value;
      const nextDisplayed=nextMode==="calibration"?nextCalibration:nextMode==="sequence"?nextSequence:candidate;
      if(pair?.handles.length===2)pair.validateNames(nextDisplayed.describe().morphMatrix.rows.map(row=>row.name));
      if(!isCurrent())return;simulation=candidate;calibration=nextCalibration;sequenceSimulation=nextSequence;validatedScenario=scenario;previewMode=nextMode;descriptor=simulation.describe();render();invalidateMeasurement();
      if($("live").checked&&pair?.handles.length===2){try{await apply(isCurrent);}catch(error){error.configurationAccepted=true;throw error;}}
    }});
    validatedScenario=readScenario();calibration=makeCalibration(simulation.config,validatedScenario);
    host=await MorphbenchAddon.connect();
    const required=["models.list","previews.create","previews.close","previews.morphs.get","previews.morphs.set","previews.link","previews.view.get","previews.view.set","previews.geometry","previews.scene.get"];
    const missingMethods=required.filter(name=>!host.capabilities.includes(name));
    if(missingMethods.length)throw new Error("В Morphbench недоступны обязательные методы: "+missingMethods.join(", "));
    pair=new api.PreviewPair(MorphbenchAddon,host.capabilities);
    const models=await MorphbenchAddon.request("models.list");
    for(const model of models.entries)option($("model"),model.name,model.name);
    populate();sequenceForm.replace(scenarioApi.example);render();
    $("source").textContent="C++ / WASM: "+(catalog.source?.revision||catalog.source?.commit||"локальные исходники")+". Матрицы, предварительная нагрузка и изменения состояния получены от того же C++-ядра, что используется модом.";
    $("activity").addEventListener("change",renderForecast);$("units").addEventListener("input",()=>{if(!busy)renderForecast();});
    $("profile").addEventListener("change",()=>action(async()=>{const selected=$("profile").value;await pair.close();simulation.setProfile(selected);calibration=makeCalibration(simulation.config,validatedScenario);sequenceSimulation=replaySequence(simulation.config,selected);populate();await sync();},"Профиль выбран. Откройте подходящую модель."));
    $("model").addEventListener("change",()=>action(async()=>{invalidateMeasurement();await pair.close();render();},"Модель выбрана. Откройте пару для сравнения."));
    bind("open",async()=>{invalidateMeasurement();if(!$("model").value)throw new Error("Выберите модель из каталога.");await pair.open($("model").value,simulation.describe().morphMatrix.rows.map(row=>row.name));if($("live").checked)await apply();else await pair.frame();render();},"Пара открыта. Слева исходная форма, справа результат.");
    bind("close",async()=>{invalidateMeasurement();await pair.close();render();},"Модели закрыты.");
    bind("apply",async()=>{await apply();invalidateMeasurement();},"Форма применена в масштабе исходного тела.");
    for(const [id,yaw] of [["front",0],["side",90],["back",180]])bind(id,()=>pair.frame({yaw,pitch:0,zoom:1.25,pan:[0,0]}),"Ракурс и масштаб обеих моделей выровнены.");
    bind("torso",()=>pair.frame({zoom:2,pan:[0,-24]}),"Корпус показан крупно в одинаковом масштабе.");
    bind("align",()=>pair.frame(),"Масштаб и положение выровнены по исходному телу.");
    $("sequenceAdd").addEventListener("click",()=>{sequenceForm.append();sequenceForm.dirty();});
    $("sequenceExample").addEventListener("click",()=>{sequenceForm.replace(scenarioApi.example);sequenceForm.dirty();});
    $("sequenceNutrition").addEventListener("click",()=>{$("nutritionMode").closest("details").open=true;});
    bind("sequenceRun",async()=>{
      const definition=sequenceForm.definition(survivalSample());
      const candidate=replaySequence(simulation.config,simulation.profile,definition);
      sequenceDefinition=definition;sequenceSimulation=candidate;
      $("previewMode").value="sequence";previewMode="sequence";
      $("sequenceStatus").textContent="";
      await sync();
    },"Последовательность рассчитана от исходной формы.");
    bind("train",async()=>{simulation.act("activity",{day:simulation.result.day,activity:$("activity").value,units:number("units",Number.MIN_VALUE,10000),survival:survivalSample()});$("previewMode").value="actual";previewMode="actual";await sync();},"Действие учтено. Дневной лимит применяется отдельно к каждой области.");
    bind("nextDay",async()=>{simulation.act("advance",{day:simulation.result.day+1,survival:survivalSample()});$("previewMode").value="actual";previewMode="actual";await sync();},"Прошёл один игровой день.");
    bind("advanceHours",async()=>{simulation.act("advance",{day:simulation.result.day+number("hours",0,87600)/24,survival:survivalSample()});$("previewMode").value="actual";previewMode="actual";await sync();},"Игровые часы переведены вперёд. Нагрузка не добавлена.");
    bind("rest",async()=>{simulation.act("advance",{day:simulation.result.day+number("restDays",0,3650),survival:survivalSample()});$("previewMode").value="actual";previewMode="actual";await sync();},"Время бездействия учтено, включая период сохранения формы.");
    bind("repeat",async()=>{
      const days=number("trainingDays",1,365),units=number("units",Number.MIN_VALUE,10000),activity=$("activity").value,survival=survivalSample();
      if(!Number.isInteger(days))throw new Error("Введите целое число дней.");
      if(simulation.scenario.steps.length+days>2048)throw new Error("Сценарий превысит 2048 шагов. Начните заново или сохраните отчёт.");
      const candidate=simulation.reconfigured(simulation.config);
      for(let i=0;i<days;i++){
        candidate.act("activity",{day:candidate.result.day+1,activity,units,survival});
        if(i%10===0){status("Тренировка: день "+(i+1)+" из "+days);await new Promise(resolve=>requestAnimationFrame(resolve));}
      }
      simulation=candidate;$("previewMode").value="actual";previewMode="actual";
      await sync();
    },"Ежедневные действия рассчитаны. На каждом дне выполнен один пакет выбранной активности.");
    bind("reset",async()=>{simulation.act("initial",{day:0,survival:survivalSample()});$("previewMode").value="actual";previewMode="actual";await sync();},"Исходная форма восстановлена.");
    bind("roundtrip",async()=>{const before=simulation.result.state.slice();const result=simulation.call("decode");if(JSON.stringify(before)!==JSON.stringify(result.state))throw new Error("Байты состояния изменились после загрузки.");},"Сохранение и загрузка: байты состояния совпадают.");
    bind("geometry",async()=>{
      if(!host.capabilities.includes("previews.geometry"))throw new Error("Хост не предоставляет геометрию независимой модели.");
      if(JSON.stringify(pair.applied)!==JSON.stringify(displaySimulation().result.morphs))throw new Error("Сначала примените показанную форму к модели, затем измерьте геометрию.");
      measurement=await pair.measure();measurement.previewMode=previewMode;measurement.previewState=displaySimulation().result.state.slice();
      const changed=measurement.shapes.reduce((s,x)=>s+x.changed,0),total=measurement.shapes.reduce((s,x)=>s+x.vertices,0),max=Math.max(0,...measurement.shapes.map(x=>x.maxDisplacement));
      $("measurement").textContent="Изменено вершин: "+changed+" / "+total+". Максимальное смещение: "+max.toFixed(6)+" игровых единиц. Дельты TRI квантованы хостом.";
    },"Геометрия измерена через публичный API Morphbench.");
    bind("export",async()=>{
      const snapshot=simulation.snapshot(catalog.source);
      snapshot.geometry=measurement?.epoch===pair.epoch&&measurement.resource===pair.resource&&JSON.stringify(measurement.previewState)===JSON.stringify(displaySimulation().result.state)?measurement:null;
      snapshot.previewMode=previewMode;snapshot.previewScenario=JSON.parse(JSON.stringify(validatedScenario));snapshot.previewResult=JSON.parse(JSON.stringify(displaySimulation().result));
      snapshot.interactionSequence=sequenceDefinition;
      snapshot.interactionReplay=sequenceSimulation?.scenario??null;
      snapshot.model=pair.resource;snapshot.selectedModel=$("model").value;snapshot.previewApplied=pair.applied;
      const text=JSON.stringify(snapshot,null,2);$("report").value=text;
      if(host.capabilities.includes("exports.prepare"))await MorphbenchAddon.request("exports.prepare",{filename:"living-physique-workbench.json",format:"json",text});
      $("report").closest("details").open=true;
    },"Отчёт подготовлен. Можно сохранить файл через Morphbench или скопировать текст.");
    $("importFile").addEventListener("change",()=>action(async()=>{
      const file=$("importFile").files[0];if(!file)return;$("importFile").value="";
      if(file.size>4194304)throw new Error("Файл превышает 4 МиБ. Лимит конфигурации C++ — 1 МиБ.");
      const data=JSON.parse(await file.text());
      // Validate candidate before closing the current preview or replacing state.
      const candidate=importSimulation(data),nextScenario=importScenario(data,candidate.config);
      const nextCalibration=makeCalibration(candidate.config,nextScenario,candidate.profile);
      const keepSequence=!data.state&&!data.config&&(Object.hasOwn(data,"rules")||typeof data.id==="string");
      const nextDefinition=keepSequence?sequenceDefinition:data.interactionSequence??null;
      const nextSequence=replaySequence(candidate.config,candidate.profile,nextDefinition);
      if(data.previewMode==="sequence"&&!nextSequence)throw new Error("В отчёте нет показанной последовательности.");
      if(pair.handles.length===2&&candidate.profile===simulation.profile){
        pair.validateNames(candidate.describe().morphMatrix.rows.map(row=>row.name));
      }else if(pair.handles.length){
        await pair.close();
      }
      simulation=candidate;calibration=nextCalibration;validatedScenario=nextScenario;sequenceDefinition=nextDefinition;sequenceSimulation=nextSequence;
      if(data.previewMode==="calibration"||data.previewMode==="actual"||data.previewMode==="sequence")previewMode=data.previewMode;
      else if(data.state)previewMode="actual";
      else if(previewMode==="sequence"&&!sequenceSimulation)previewMode="calibration";
      $("previewMode").value=previewMode;populate();await sync();
      if(!keepSequence){sequenceForm.replace(sequenceDefinition?.steps??scenarioApi.example);$("sequenceStatus").textContent="";}
    },"JSON проверен C++-ядром и загружен."));
    $("nutritionMode").addEventListener("change",()=>editor.schedule());
    for(const id of ["scenarioActivity","scenarioUnits","scenarioDays","scenarioRest","scenarioFood","survivalSample","survivalHunger","survivalThreshold"]){$(id).addEventListener("input",()=>{$("previewMode").value="calibration";editor.schedule();});}
    $("previewMode").addEventListener("change",()=>action(()=>{previewMode=$("previewMode").value;return sync();},"Источник формы выбран."));
    bind("feed",async()=>{simulation.act("feed",{day:simulation.result.day,portions:number("foodUnits",Number.MIN_VALUE,10000),survival:survivalSample()});$("previewMode").value="actual";previewMode="actual";await sync();},"Порции питания учтены C++-ядром.");
    bind("exportSettings",()=>prepareNative("settings.json",simulation.config.settings),"Подготовлен settings.json. Сохраните его в SKSE/Plugins/LivingPhysique/.");
    bind("exportBodyProfile",()=>{const profile=simulation.config.profiles.find(p=>p.id===$("exportProfile").value);return prepareNative(profile.id+".json",profile);},"Профиль подготовлен. Сохраните его в SKSE/Plugins/LivingPhysique/profiles/.");
    bind("exportConfig",()=>prepareNative("living-physique-configuration.json",simulation.config),"Конфигурация стенда подготовлена. Для мода используйте отдельные settings.json и файлы профилей.");
    status("C++ → WebAssembly готово. Выберите профиль и модель.");
  }catch(error){console.error(error);status(error.message,true);for(const c of document.querySelectorAll("button,select,input"))c.disabled=true;}
})();
