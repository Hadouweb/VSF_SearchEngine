import {serviceTypes as types,proposals,serviceView} from "./propositions.js";
import {integrate} from "./dossiers.js";
import {mountSheet} from "./fiche.js";
import {sheetObservations,contextTags} from "./observations.js";
import {titles,satelliteLink} from "./tarifs.js";
"use strict";
const $ = id => document.getElementById(id);
const esc = v => String(v ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fold = v => String(v).normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
const date = v => new Date(v).toLocaleDateString("fr-FR",{day:"numeric",month:"short",year:"numeric"});
function link(url, label="") {
    try {
        const u = new URL(url,typeof url==="string"&&url.startsWith("/api/vsf/datatourisme/")?location.origin:undefined);
        if (["http:","https:"].includes(u.protocol))
            return `<a href="${esc(u.href)}" target="_blank" rel="noopener noreferrer">${esc(label||u.hostname.replace(/^www\./,""))} ↗</a>`;
    } catch {}
    return esc(url);
}
const labels = {
    archive:"Archive", pending:"En attente de la catégorie", declared:"Déclaré par la source",
    gps:"Rapprochement en attente",
    all:"Tous", enrich:"Enrichissement", correct:"Correction", spot:"Nouveau spot",
    service:"Nouveau service", restrict:"Restriction", conflict:"Contradiction",
    delete:"Suppression proposée", history:"Retrait ou fusion", confirm:"Confirmation",
    near:"Service proche", review:"À vérifier", maintained:"Valeur VSF maintenue",
    notes:"Description", mentions:"Mentions de services", technical:"Données techniques", indirect:"Indice indirect"
};
const servicePaths={water:"water",toilets:"toilets",shower:"shower",trash:"trash",
    dump:"dump",waste:"dump",electricity:"power",picnic_table:"picnic",mobile_antenna:"antenna"};
function pointTitle(p){
    const name=p.name||types[p.type]||p.type;
    if(!["spot","service"].includes(p.kind)||!Number.isSafeInteger(p.id)||p.id<=0||p.id>2147483647)
        return esc(name);
    const segment=Object.hasOwn(servicePaths,p.type)?servicePaths[p.type]:"service";
    const path=p.kind==="spot"?"spots":"services/"+segment;
    // VSF redirige vers le nom public à partir de l’ID, même après un renommage.
    return link(`https://vanspotfinder.com/fr/${path}/site-${p.id}`,name);
}
const prices={free:"Gratuit",paid:"Payant",included:"Inclus",unknown:"Tarif inconnu"};
const order=["delete","correct","conflict","restrict","enrich","service","history","review","confirm","maintained","near","indirect",...contextTags];
const badge = (tag,n="") => `<span class="tag ${tag}">${labels[tag]}${n ? " · "+n : ""}</span>`;
const price = p => [prices[p.pricing],p.charge].filter(Boolean).join(" · ");
const readingStates={vide_verifie_copie:"Champ vide dans la copie",absent_du_releve:"Absent du relevé",
    non_lu:"Non lu",masque:"Valeur masquée",inconnu:"Valeur inconnue",sans_cible:"Aucune fiche attribuée"};
const targetStates={fort:"correspondance forte",incertain:"identité incertaine",candidat:"candidat",
    rattache:"rattaché",reference:"référence à vérifier",indirect:"autre équipement cité",
    ambigu:"plusieurs cibles",a_identifier:"à identifier",historique:"historique",voisin:"voisin"};
const destinations={champ:"Champ VSF",fait:"Fait documentaire",description:"Description",preuve:"Indice de contrôle"};
function businessReading(m){
    if(!m)return "";
    const c=m.cible;
    const name=c.type==="spot"?"Spot":types[c.fonction]||"Service";
    return `<div class="reading"><strong>${esc(name)}${c.id?" #"+esc(c.id):""} · ${esc(targetStates[c.statut])}</strong>
        ${m.lectures.map(l=>`<div>${esc(l.libelle)} <small>· ${esc(destinations[l.destination])}</small></div>`).join("")}</div>`;
}
function proof(f,open,focusId){
    if(f.short)return `<section class="fact"><div class="facttitle"><b>${esc(f.champ)}</b>${badge(f.tag)}</div>
        <p><strong>${f.field==="gps"?satelliteLink(f.documentaire):esc(f.documentaire)}</strong></p>
        ${f.reason?`<p class="reason">${esc(f.reason)}</p>`:""}
        ${f.extrait?`<blockquote>${esc(f.extrait)}</blockquote>`:""}
        <div class="sources">${link(f.url,f.url.startsWith("/")?"DATAtourisme":"Voir la source")}
        ${f.page?" · p. "+esc(f.page):""} ${f.date?" · "+date(f.date):""}</div>
        ${f.sha256?`<small class="hash">SHA-256 · ${esc(f.sha256)}</small>`:""}</section>`;
    const indirect=f.indirect?.includes(focusId);
    const readings=f.metier?.lectures||[];
    const value=v=>({yes:"Oui",no:"Non",...prices,...types})[v]??v;
    const val=readings.length?readings.map(l=>{
        const label=readings.length>1?l.libelle+" — ":"";
        return label+(readingStates[l.etat_lecture]??value(l.valeur_actuelle));
    }).join(" · "):f.metier?"Non classé":value(f.current);
    const reference=f.vsf || "Non renseigné";
    return `<section class="fact"><div class="facttitle"><b>${esc(f.champ)}</b>${indirect?'<span class="tag">Indice indirect</span>':badge(f.tag)}</div>
        ${indirect?'<p class="reason">La fiche mentionne un autre équipement. Vérifier le lien avec le service sélectionné.</p>':""}
        ${businessReading(f.metier)}
        <div class="compare"><div><small>${f.metier?"Copie VSF":val!=null?"Champ VSF":"Valeur de référence"}</small>
        <span>${esc(val??reference)}</span></div>
        <div><small>Découverte documentaire</small><strong>${esc(f.documentaire)}</strong></div></div>
        ${f.reason?`<p class="reason">${esc(f.reason)}</p>`:""}
        <details ${open?"open":""}><summary>Voir la preuve · document ${f.document} · ${date(f.date)}</summary>
        <blockquote>${esc(f.extrait)}</blockquote>
        <div class="sources">${link(f.url)} <button data-page="${f.document}">Texte intégral</button> <a href="/api/documents/${f.document}/raw" download>Archive ↓</a></div>
        <p>Lecture initiale · ${esc(f.statut)} · ${esc(reference)}</p>
        <small class="hash">SHA-256 · ${esc(f.sha256)}</small></details></section>`;
}
const sections={edit:"Modifications",new:"Nouveaux",gps:"Rapprochements à vérifier"};
const kinds={spot:"Spots",service:"Services"};
const tags=["enrich","correct","conflict","review","pending","restrict","confirm","delete",...contextTags];
const groupId=item=>item.g.info.groupe;
const parent=g=>entries.find(x=>x.g===g&&x.kind==="spot");
const town=x=>x.record?.slug||fold(x.g.info.commune||"").replaceAll(" ","-");
let entries=[],groups=[],meta,current,byId,city="",category="",filter="all",action="edit",kind="spot";
let missing=false;
function title(x){
    const name=x.point?.name||x.g.info.nom;
    return x.kind==="service"?[types[x.serviceType]||x.serviceType,name].filter((v,i,a)=>v&&a.indexOf(v)===i).join(" · "):name;
}
function itemButton(x){
    const i=x.g.info;
    const keys=[filter,...order].filter((k,pos,list)=>x.tags[k]&&list.indexOf(k)===pos);
    let chips=keys.slice(0,2).map(k=>badge(k,x.tags[k]>1?x.tags[k]:"")).join("");
    if(x.action==="new")chips=x.uncertain?badge("review"):badge(x.kind);
    if(x.action==="gps")chips=badge("gps");
    const ref=x.point?(x.kind==="service"?"Service":"Spot")+" #"+x.point.id:x.g.compact?"":"G"+i.groupe;
    return `<button class="result" data-index="${x.index}" aria-pressed="${current===x}">
        <span class="line"><small>${esc(i.commune)}</small><small>${esc(ref)}</small></span>
        <b>${esc(title(x))}</b><span class="badges">${chips}</span></button>`;
}
function matches(x,q){
    const ref=/^(spot|service|g)\s*#?(\d+)$/.exec(q);
    if(ref)return ref[1]==="g"?groupId(x)===Number(ref[2]):x.kind===ref[1]&&x.point?.id===Number(ref[2]);
    return q.split(/\s+/).every(t=>x.terms.includes(t));
}
function updateFilters(){
    const visible=entries.filter(x=>!x.contextOnly||x===current);
    const cities=new Map(visible.filter(x=>town(x)).map(x=>[town(x),x.record?.city||x.g.info.commune||town(x)]));
    const all=visible.filter(x=>!city||town(x)===city);
    $("filters").innerHTML=Object.entries(sections).map(([k,name])=>
        `<button data-action="${k}" aria-pressed="${action===k}">${name} <b>${all.filter(x=>x.action===k).length}</b></button>`).join("");
    const scope=all.filter(x=>x.action===action);
    const base=scope.filter(x=>x.kind===kind);
    const options=(pairs,v)=>pairs.map(([key,name])=>`<option value="${esc(key)}" ${v===key?"selected":""}>${esc(name)}</option>`).join("");
    const equipment=[...new Set(base.map(x=>x.serviceType).filter(Boolean))].map(k=>[k,types[k]||k]);
    $("facets").innerHTML=`<div class="scope" ${action==="gps"?"hidden":""}>${Object.entries(kinds).map(([k,name])=>
        `<button data-kind="${k}" aria-pressed="${k===kind}">${name} <b>${scope.filter(x=>x.kind===k).length}</b></button>`).join("")}</div>
        <select id="city" aria-label="Commune"><option value="">Toutes les communes</option>
        ${options([...cities].sort((a,b)=>a[1].localeCompare(b[1],"fr")),city)}</select>
        ${kind==="service"?`<select id="category" aria-label="Équipement"><option value="">Tous les équipements</option>${options(equipment,category)}</select>`:""}
        <select id="change" aria-label="Observation" ${action==="gps"?"hidden":""}><option value="all">Toutes les observations</option>
        ${options(tags.filter(k=>base.some(x=>x.tags[k])).map(k=>[k,labels[k]]),filter)}</select>`;
    $("city").onchange=e=>{city=e.target.value;reset();};
    $("change").onchange=e=>{filter=e.target.value;current=null;refresh(true,true);};
    if($("category"))$("category").onchange=e=>{category=e.target.value;current=null;refresh(true,true);};
    const q=fold($("query").value.trim());
    return base.filter(x=>(filter==="all"||x.tags[filter])&&(!category||x.serviceType===category)&&matches(x,q));
}
function refresh(toTop=false,push=false){
    const list=updateFilters();
    if(!list.includes(current)&&!missing)current=list[0];
    $("total").textContent=list.length+(list.length===1?" fiche":" fiches");
    $("results").innerHTML=list.map(itemButton).join("");
    if(current){
        mountSheet({g:current.g,item:current,meta,labels,types,pointTitle,price,link,proof});
    }else{
        $("detail").innerHTML=missing?
            '<section class="empty" role="status">Fiche indisponible. Choisissez une fiche dans la liste.</section>':
            '<section class="empty">Aucune fiche pour ces critères. <button data-clear>Réinitialiser</button></section>';
    }
    const url=new URLSearchParams({section:action,cible:kind});
    if(current)url.set("groupe",groupId(current));
    if(current?.kind==="service"){
        if(current.point)url.set("service",current.point.id);
        else url.set("nouveau",current.serviceType);
    }
    if(filter!=="all")url.set("type",filter);
    if(category)url.set("equipement",category);
    if(city)url.set("commune",city);
    if($("query").value.trim())url.set("q",$("query").value.trim());
    const href="?"+url;
    if(!missing)history[push&&href!==location.search?"pushState":"replaceState"](null,"",href);
    if(toTop){
        $("results").scrollTop=0;
        window.scrollTo(0,0);
    }
    const chosen=$("results").querySelector('[aria-pressed="true"]');
    if(chosen){
        const container=$("results").getBoundingClientRect(),r=chosen.getBoundingClientRect();
        if(r.top<container.top||r.bottom>container.bottom)$("results").scrollTop+=r.top-container.top;
    }
}
function reset(){
    missing=false;current=null;filter="all";category="";$("query").value="";
    refresh(true,true);
}
function openItem(x){
    if(!x)return;
    action=x.action;kind=x.kind;current=x;missing=false;
    filter="all";category="";$("query").value="";
    if(city!==town(x))city="";
    refresh(true,true);
    if(innerWidth<850)$("detail").scrollIntoView();
}
function restore(){
    const p=new URLSearchParams(location.search);
    const group=p.get("groupe"),id=p.get("service"),spot=p.get("spot"),candidate=p.get("nouveau");
    const legacy=p.get("section");
    action=legacy==="gps"?"gps":legacy==="new"||legacy==="unassigned"||candidate?"new":"edit";
    kind=p.get("cible")==="service"||id||candidate?"service":"spot";
    const requested=p.get("fiche")||group;
    current=byId.get(requested)||byId.get(group+"/"+(candidate||"spot"))||entries.find(x=>String(groupId(x))===group&&x.kind===kind&&
        (!candidate||x.serviceType===candidate)&&(!id||x.point?.id===Number(id)));
    if(!current&&id)current=byId.get("service-"+id);
    if(!current&&spot)current=byId.get("spot-"+spot)||entries.find(x=>x.action==="gps"&&x.point.id===Number(spot));
    if(!current&&p.has("document"))current=entries.find(x=>x.g.docs.some(d=>d.id===Number(p.get("document"))));
    if(!current&&!p.size)current=entries.find(x=>x.action===action&&x.kind===kind)??entries[0];
    missing=!!(requested||id||spot)&&!current;
    if(current){kind=current.kind;action=current.action;}
    if(action==="gps")kind="spot";
    city=entries.some(x=>town(x)===p.get("commune"))?p.get("commune"):"";
    category=kind==="service"&&Object.hasOwn(types,p.get("equipement"))?p.get("equipement"):"";
    filter=action==="gps"?"all":tags.includes(p.get("type"))?p.get("type"):legacy==="remove"?"delete":"all";
    $("query").value=p.get("q")||"";
    const panel=location.hash==="#tarifs"?"moteur":location.hash.slice(1);
    refresh();
    if(current&&["moteur","fiabilite","datatourisme"].includes(panel))$("detail").querySelector(`[data-panel="${panel}"]`)?.click();
    else if(current&&Object.hasOwn(titles,panel))$("detail").querySelector(`.price-choice[data-price="${panel}"]`)?.click();
}
function indexReview({data,web}){
    groups=data.groups;meta=data.meta;
    groups.sort((a,b)=>a.info.nom.localeCompare(b.info.nom,"fr"));
    const all=proposals(groups);
    entries=all.filter(x=>x.action!=="remove");
    for(const x of all.filter(x=>x.action==="remove")){
        let target=entries.find(y=>y.g===x.g&&y.kind===x.kind&&y.point?.id===x.point.id);
        if(!target){target=serviceView(x.g,x.point);entries.push(target);}
        target.contextOnly=false;
        target.facts.push(...x.facts);
        target.tags.delete=x.facts.length;
    }
    // Les services vus seulement dans le voisinage restent joignables depuis le lieu.
    const linked=new Set(entries.map(x=>x.point));
    for(const g of groups)for(const s of g.services){
        if(!linked.has(s))
            entries.push({...serviceView(g,s),contextOnly:!g.fiabilite?.some(r=>r.kind==="service"&&r.id===s.id)});
    }
    byId=integrate(entries,web?.records||[],data.nouveautes_dt);
    for(const [index,x] of entries.entries()){
        if(x.point){
            const base=data.confiance?.[x.kind+"-"+x.point.id];
            x.confidence=x.g.compact&&x.record?.confiance?x.record.confiance:base??x.record?.confiance;
        }
        x.index=index;
        x.uncertain=x.action==="unassigned"||x.record?.state==="review";
        if(x.uncertain)x.action="new";
        x.sheet=sheetObservations(x);
        x.tags=x.sheet.filters;
        x.terms=fold([title(x),x.record?.city,x.g.info.nom,x.g.info.commune,x.point?.id,x.g.info.spot,x.record?.keywords,
            x.g.datatourisme?.fields?.name,x.g.datatourisme?.producteur,...x.facts.flatMap(f=>[f.champ,f.documentaire,f.document,f.url])].join(" "));
    }
    $("summary").textContent=web?"Spots et services":"Sources web indisponibles";
    refreshStamp();
}
function refreshStamp(){
    const production=meta.source==="production", captured=new Date(meta.date);
    const stale=production && Date.now()-captured.getTime()>35*60*1000;
    $("stamp").textContent=(production?"Production · ":"")+"VSF en lecture seule · "+
        captured.toLocaleString("fr-FR",{dateStyle:"short",timeStyle:"short"})+
        (stale?" · Données à actualiser":"");
}
let checking=false;
function busy(){
    return document.hidden||document.activeElement===$("query")||
        document.querySelector("dialog[open], [data-gps]:disabled");
}
async function checkReview(){
    if(checking||busy())return;
    checking=true;
    try{
        const response=await fetch("/api/vsf/revue?section=version",{cache:"no-store"});
        if(!response.ok)return;
        const latest=await response.json();
        if(!latest.date||latest.date===meta.date&&latest.gps_version===meta.gps_version)return;
        const next=await readReview();
        if(busy()||!next.web)return;
        const y=window.scrollY,left=document.querySelector(".matrix")?.scrollLeft;
        const changes=document.querySelector('[data-mode="changes"][aria-pressed="true"]');
        const expanded=[...document.querySelectorAll('[data-fold][aria-expanded="true"]')].map(b=>b.dataset.fold);
        const before=current;
        indexReview(next);
        restore();
        if(before&&current&&groupId(before)===groupId(current)){
            if(changes)document.querySelector('[data-mode="changes"]')?.click();
            for(const section of expanded)document.querySelector(`[data-fold="${section}"][aria-expanded="false"]`)?.click();
            const matrix=document.querySelector(".matrix");
            if(matrix&&left)matrix.scrollLeft=left;
            window.scrollTo(0,y);
        }
    }catch{
        // Garder la fiche consultable si une synchronisation est en cours.
    }finally{
        checking=false;
    }
}
function start(initial){
    indexReview(initial);
    if(meta.source==="production"){
        setInterval(()=>{refreshStamp();checkReview();},60000);
        document.addEventListener("visibilitychange",checkReview);
        window.addEventListener("focus",checkReview);
        window.addEventListener("pageshow",e=>{if(e.persisted)checkReview();});
    }
    $("filters").onclick=e=>{
        const b=e.target.closest("[data-action]");if(!b)return;
        action=b.dataset.action;
        if(action==="gps")kind="spot";
        reset();
    };
    $("facets").onclick=e=>{
        const b=e.target.closest("[data-kind]");if(!b)return;
        kind=b.dataset.kind;reset();
    };
    $("query").oninput=()=>{
        current=null;missing=false;
        const ref=/^(service|spot|g)\s*#?(\d+)$/i.exec($("query").value.trim());
        if(ref){
            const key=ref[1].toLowerCase(),id=Number(ref[2]);
            current=key==="g"?parent(groups.find(g=>g.info.groupe===id)):byId.get(key+"-"+id)||
                entries.find(x=>x.kind===key&&x.point?.id===id);
            if(current){action=current.action;kind=current.kind;city=category="";filter="all";}
        }
        refresh(true);
    };
    $("reset").onclick=()=>{city="";reset();};
    $("results").onclick=e=>{
        const b=e.target.closest("[data-index]");if(!b)return;
        current=entries[+b.dataset.index];missing=false;
        refresh(true,true);
        if(innerWidth<850)$("detail").scrollIntoView();
    };
    $("detail").onclick=e=>{
        if(e.target.closest("[data-clear]"))return $("reset").click();
        const related=e.target.closest("[data-target]");
        if(related)return openItem(byId.get(related.dataset.target));
        const candidate=e.target.closest("[data-candidate]");
        if(candidate)return openItem(current.candidates.find(c=>c.serviceType===candidate.dataset.candidate));
        const s=e.target.closest("[data-service]");
        if(s)return openItem(+s.dataset.service?entries.find(x=>x.g===current.g&&x.kind==="service"&&x.point?.id===+s.dataset.service):parent(current.g));
    };
    $("inspect").addEventListener("click",e=>{
        const page=e.target.closest("[data-page]");
        if(page)readProof(page.dataset.page);
    });
    window.addEventListener("popstate",restore);
    restore();
}
async function readReview(retry=true){
    const read=async suffix=>{
        const response=await fetch("/api/vsf/revue"+suffix,{cache:"no-store"});
        if(!response.ok)throw Error("Lecture indisponible");
        return response.json();
    };
    const [data,web]=await Promise.all([read(""),read("?section=dossiers").catch(()=>null)]);
    if(web&&(web.date!==data.meta.date||web.gps_version!==data.meta.gps_version)){
        if(retry)return readReview(false);
        return {data,web:null};
    }
    return {data,web};
}
let proofToken=0;
async function readProof(id){
    if(!/^\d+$/.test(id))return;
    const token=++proofToken;
    const modal=$("proof");
    $("proof-title").textContent="Document "+id;
    $("proof-text").textContent="Lecture de la preuve…";
    modal.showModal();
    modal.scrollTop=0;
    try{
        const r=await fetch("/api/documents/"+id);
        if(!r.ok)throw Error();
        const d=await r.json();
        if(token!==proofToken)return;
        $("proof-title").textContent=d.title||"Document "+id;
        $("proof-text").textContent=d.full_content||d.content||"Texte indisponible.";
    }catch{
        if(token===proofToken)$("proof-text").textContent="Texte indisponible. L’extrait reste consultable dans le dossier.";
    }
}
readReview().then(start).catch(()=>{
    $("summary").textContent="Revue indisponible";
    $("detail").innerHTML='<section class="empty" role="alert">Lecture indisponible. <a href="">Réessayer</a></section>';
});
