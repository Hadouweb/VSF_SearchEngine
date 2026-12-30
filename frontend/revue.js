import {serviceTypes as types,proposals,serviceView} from "./propositions.js";
import {discoveries,mountDiscovery} from "./nouveautes-dt.js";
import {mountSheet} from "./fiche.js?v=dt2";
import {addReliability,levels,matchLevel,sorts,rankItems,scoreBadge} from "./fiabilite.js?v=dt1";
import {matchesDecision,titles,titleFor} from "./tarifs.js?v=mairies1";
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
    all:"Tous", enrich:"Enrichissement", correct:"Correction", spot:"Nouveau spot",
    service:"Nouveau service", restrict:"Restriction", conflict:"Contradiction",
    delete:"Suppression proposée", history:"Retrait ou fusion", confirm:"Confirmation",
    near:"Service proche", review:"À vérifier"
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
const order=["delete","correct","conflict","restrict","enrich","service","history","confirm","near","review"];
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
    const indirect=f.indirect?.includes(focusId);
    const readings=f.metier?.lectures||[];
    const value=v=>({yes:"Oui",no:"Non",...prices,...types})[v]??v;
    const val=readings.length?readings.map(l=>{
        const label=readings.length>1?l.libelle+" — ":"";
        return label+(readingStates[l.etat_lecture]??value(l.valeur_actuelle));
    }).join(" · "):f.metier?"Non classé":value(f.current);
    const benchmark=f.vsf || "Non renseigné";
    return `<section class="fact"><div class="facttitle"><b>${esc(f.champ)}</b>${indirect?'<span class="tag">Indice indirect</span>':badge(f.tag)}</div>
        ${indirect?'<p class="reason">La fiche mentionne un autre équipement. Vérifier le lien avec le service sélectionné.</p>':""}
        ${businessReading(f.metier)}
        <div class="compare"><div><small>${f.metier?"Copie VSF":val!=null?"Champ VSF":"Repère du benchmark"}</small>
        <span>${esc(val??benchmark)}</span></div>
        <div><small>Découverte documentaire</small><strong>${esc(f.documentaire)}</strong></div></div>
        ${f.reason?`<p class="reason">${esc(f.reason)}</p>`:""}
        <details ${open?"open":""}><summary>Voir la preuve · document ${f.document} · ${date(f.date)}</summary>
        <blockquote>${esc(f.extrait)}</blockquote>
        <div class="sources">${link(f.url)} <button data-page="${f.document}">Texte intégral</button> <a href="/api/documents/${f.document}/raw" download>Archive ↓</a></div>
        <p>Lecture initiale · ${esc(f.statut)} · ${esc(benchmark)}</p>
        <small class="hash">SHA-256 · ${esc(f.sha256)}</small></details></section>`;
}
const sections={edit:"Modifications",new:"Nouveaux",remove:"Suppressions",fiabilite:"Fiabilité"};
const kinds={spot:"Spots",service:"Services"};
const hosts={identified:"Spot VSF identifié",candidate:"Nouveau spot proposé",uncertain:"Lieu à vérifier"};
let entries=[],groups=[],meta,current,extra;
let action="edit",kind="spot",filter="all",category="",hostFilter="";
let fieldFilter="",decisionFilter="";
let level="",sort="asc",source="";
const decisionFilters={all:"Avec preuve",arbitrer:"À arbitrer",ajouter:"Ajouter",modifier:"Modifier",conserver:"Conserver",change:"Ajout ou modification"};
function availableFields(){
    return Object.fromEntries(Object.entries({tarifs:"Tarif et tarification",...titles,category:titleFor("category",kind)})
        .filter(([k])=>kind==="service"?!["maxstay","height"].includes(k):k!=="access"));
}
const groupId=item=>item.g.info.groupe;
const parent=g=>entries.find(x=>x.g===g&&x.kind==="spot"&&x.action!=="remove");
function index(g){
    g.terms=fold([g.info.nom,g.info.commune,g.info.spot,"G"+g.info.groupe,g.spot?.name,
        ...g.facts.flatMap(f=>[f.champ,f.documentaire,f.document,f.url]),
        ...g.services.flatMap(s=>[s.id,s.name,types[s.type]]),...g.events.map(e=>e.ancien_service)].join(" "));
    g.facts.sort((a,b)=>order.indexOf(a.tag)-order.indexOf(b.tag));
    g.rank=100*(g.tags.correct||0)+10*(g.tags.conflict||0)+(g.tags.service||0)+(g.tags.enrich||0);
}
function itemButton(x){
    const i=x.g.info,service=x.kind==="service";
    const title=service?(types[x.serviceType]||x.serviceType)+" · "+(x.point?.name||i.nom):
        x.reliability&&x.point.name?x.point.name:i.nom;
    const keys=[filter,...order].filter((k,pos,list)=>x.tags[k]&&list.indexOf(k)===pos);
    let chips=keys.slice(0,2).map(k=>badge(k,x.tags[k]>1?x.tags[k]:"")).join("")+
        (keys.length>2?`<small>+${keys.length-2}</small>`:"");
    if(x.action==="new")chips=badge(x.kind)+(service?
        `<small>${x.host==="identified"?"Spot #"+i.spot:x.host==="candidate"?"Spot candidat":"Lieu à vérifier"}</small>`:"");
    if(x.action==="unassigned")chips=`<span class="tag review">${esc(i.categorie)}</span>`;
    if(x.g.discovery)chips=badge(x.kind)+`<small>DATAtourisme · ${service?(x.host==="identified"?"Spot #"+i.spot:x.host==="candidate"?"Spot proposé":"Lieu à vérifier"):esc(x.g.discovery.spot)}</small>`;
    if(x.reliability)chips=scoreBadge(x.reliability)+`<small>Historique · ${x.reliability.historique??"—"}</small>`;
    return `<button class="result" data-index="${entries.indexOf(x)}" data-group="${i.groupe}" aria-pressed="${current===x}">
        <span class="line"><small>${esc(i.commune)}</small><small>${x.point?(service?"Service":"Spot")+" #"+x.point.id:x.g.discovery?esc(x.g.datatourisme.identifiant):"G"+i.groupe}</small></span>
        <b>${esc(title)}</b><span class="badges">${chips}</span></button>`;
}
function matches(x,q){
    if(!q)return true;
    const ref=/^(spot|service|g)\s*#?(\d+)$/.exec(q);
    if(ref){
        const id=Number(ref[2]);
        if(ref[1]==="g")return groupId(x)===id;
        if(ref[1]==="spot")return x.g.info.spot===id;
        return x.kind==="service"&&x.point?.id===id;
    }
    const terms=x.kind==="service"?fold([types[x.serviceType],x.serviceType,x.point?.name,x.point?.id,x.g.info.nom,
        x.g.info.commune,x.g.info.spot,...x.facts.flatMap(f=>[f.champ,f.documentaire,f.document,f.url])].join(" ")):x.g.terms;
    const dt=x.g.datatourisme;
    if(dt?.fields&&fold(["datatourisme",dt.producteur,dt.fields.name,dt.identifiant].join(" ")).includes(q)){
        if(q==="datatourisme"&&x.kind==="service")return !!dt.services[x.serviceType];
        return true;
    }
    return terms.includes(q);
}
function updateFilters(){
    const total=(a,k)=>entries.filter(x=>!x.contextOnly&&x.action===a&&(!k||x.kind===k)).length;
    $("filters").innerHTML=Object.entries(sections).map(([k,name])=>
        `<button data-action="${k}" aria-pressed="${action===k}">${name} <b>${total(k)}</b></button>`).join("")+
        `<button type="button" data-coverage>Couverture</button><button type="button" data-explore>Exploration</button><button type="button" data-depart>Départ de zéro</button><button class="pending" data-action="unassigned" aria-pressed="${action==="unassigned"}" title="Dossiers sans spot identifié ni proposition de spot">À qualifier <b>${total("unassigned")}</b></button>`;
    let base=entries.filter(x=>!x.contextOnly&&x.action===action&&x.kind===kind);
    const facets=$("facets");
    facets.innerHTML=action==="unassigned"?
        '<p>Aucun spot identifié ou proposé. Vérifier la nature du lieu, son usage ou un éventuel doublon.</p>':
        `<div class="scope">${Object.entries(kinds).map(([k,name])=>
        `<button data-kind="${k}" aria-pressed="${k===kind}">${name} <b>${total(action,k)}</b></button>`).join("")}</div>`;
    if(action==="new"){
        const n=base.filter(x=>x.g.discovery).length;
        if(n){
            facets.insertAdjacentHTML("beforeend",`<select id="new-source" aria-label="Origine de la proposition">
                <option value="">Toutes les sources · ${base.length}</option>
                <option value="datatourisme" ${source==="datatourisme"?"selected":""}>DATAtourisme · ${n}</option>
                <option value="web" ${source==="web"?"selected":""}>Web · ${base.length-n}</option></select>`);
            $("new-source").onchange=e=>{source=e.target.value;current=extra=null;category=hostFilter=fieldFilter=decisionFilter="";refresh(true,true);};
            if(source)base=base.filter(x=>!!x.g.discovery===(source==="datatourisme"));
        }
    }
    if(action==="edit"){
        const tags=["enrich","correct","conflict","review","restrict","confirm"];
        facets.insertAdjacentHTML("beforeend",`<select id="change" aria-label="Type de modification">
            <option value="all">Toutes les observations</option>${tags.map(k=>{
                const n=base.filter(x=>x.tags[k]).length;
                return `<option value="${k}" ${k===filter?"selected":""}>${labels[k]} · ${n}</option>`;
            }).join("")}</select>`);
        $("change").onchange=e=>{filter=e.target.value;current=extra=null;refresh(true);};
    }
    if(kind==="service"&&action!=="remove"){
        const choices=Object.entries(types).map(([k,name])=>[k,name,base.filter(x=>x.serviceType===k).length]).filter(row=>row[2]);
        facets.insertAdjacentHTML("beforeend",`<select id="category" aria-label="Type de service">
            <option value="">Tous les équipements</option>${choices.map(([k,name,n])=>
            `<option value="${k}" ${k===category?"selected":""}>${name} · ${n}</option>`).join("")}</select>`);
        $("category").onchange=e=>{category=e.target.value;current=extra=null;refresh(true);};
    }
    if(action==="fiabilite"){
        if(!meta.fiabilite){
            facets.insertAdjacentHTML("beforeend",'<p role="status">Fiabilité indisponible · index OSM absent</p>');
            return [];
        }
        const available=base.filter(x=>(!category||x.serviceType===category)&&matches(x,fold($("query").value.trim())));
        facets.insertAdjacentHTML("beforeend",`<select id="level" aria-label="Niveau de fiabilité">
            <option value="">Tous les niveaux · ${available.length}</option>
            ${Object.entries(levels).map(([k,name])=>`<option value="${k}" ${k===level?"selected":""}>${name} · ${available.filter(x=>matchLevel(x.reliability,k)).length}</option>`).join("")}</select>
            <select id="sort-score" aria-label="Tri des scores">${Object.entries(sorts).map(([k,name])=>
                `<option value="${k}" ${k===sort?"selected":""}>${name}</option>`).join("")}</select>
            <span class="trust-coverage">${meta.fiabilite.rapproches} dossiers avec fiche sur ${meta.fiabilite.dossiers}</span>`);
        $("level").onchange=e=>{level=e.target.value;current=null;refresh(true,true);};
        $("sort-score").onchange=e=>{sort=e.target.value;current=null;refresh(true,true);};
        return rankItems(available.filter(x=>matchLevel(x.reliability,level)),sort);
    }
    if(action==="remove"){
        facets.insertAdjacentHTML("beforeend",'<button id="registry">Historique des retraits et fusions →</button>');
        $("registry").onclick=showRegistry;
    }
    if(action==="new"&&kind==="service"){
        facets.insertAdjacentHTML("beforeend",`<select id="host" aria-label="Rattachement au spot">
            <option value="">Tous les rattachements</option>${Object.entries(hosts).map(([k,name])=>
            `<option value="${k}" ${k===hostFilter?"selected":""}>${name} · ${base.filter(x=>x.host===k).length}</option>`).join("")}</select>
            <p>Position et accès à vérifier pour chaque service.</p>`);
        $("host").onchange=e=>{hostFilter=e.target.value;current=extra=null;refresh(true);};
    }
    if(current?.contextOnly)extra=current;
    if(extra)base.unshift(extra);
    const q=fold($("query").value.trim());
    const pool=base.filter(x=>(filter==="all"||x.tags[filter])&&(!category||x.serviceType===category)&&
        (!hostFilter||x.host===hostFilter)&&matches(x,q));
    if(action==="new"&&source==="datatourisme")return pool;
    if(meta.moteur_indisponible){
        facets.insertAdjacentHTML("beforeend",'<p role="status">Décisions indisponibles · index OSM absent</p>');
        return pool;
    }
    if(action!=="remove"){
        function selector(id,title,options,selected,match){
            const choices=Object.entries(options).map(([k,name])=>{
                const n=pool.filter(x=>match(x,k)).length;
                return `<option value="${k}" ${k===selected?"selected":""}>${name} · ${n}</option>`;
            });
            facets.insertAdjacentHTML("beforeend",`<select id="${id}" aria-label="${title}">
                <option value="">${title}</option>${choices.join("")}</select>`);
            $(id).onchange=e=>{
                if(id==="field")fieldFilter=e.target.value;
                else decisionFilter=e.target.value;
                current=extra=null;
                refresh(true,true);
            };
        }
        selector("field","Tous les champs du moteur",availableFields(),fieldFilter,(x,k)=>matchesDecision(x,k,decisionFilter));
        selector("decision","Décisions du moteur",decisionFilters,decisionFilter,(x,k)=>matchesDecision(x,fieldFilter,k));
    }
    return pool.filter(x=>matchesDecision(x,fieldFilter,decisionFilter));
}
function showRegistry(){
    const register=new Map();
    for(const g of groups)for(const e of g.events){
        const key=e.ancien_service;
        if(!register.has(key))register.set(key,{...e,sites:[]});
        register.get(key).sites.push(g);
    }
    $("inspect-title").textContent="Historique · "+register.size+" services";
    $("inspect-body").innerHTML='<p>Décisions déjà enregistrées dans la copie VSF. Les dossiers cités sont situés dans le voisinage.</p>'+
        [...register.values()].map(e=>`<div class="source-card"><b>Service #${esc(e.ancien_service)} · ${e.conserve?"fusionné avec #"+esc(e.conserve):"retiré"}</b>
            ${e.sites.map(g=>`<p><button data-history="${g.info.groupe}">G${g.info.groupe} · ${esc(g.info.nom)} →</button></p>`).join("")}</div>`).join("");
    $("inspect-body").onclick=e=>{
        const b=e.target.closest("[data-history]");if(!b)return;
        $("inspect").close();openItem(parent(groups.find(g=>g.info.groupe===+b.dataset.history)));
    };
    $("inspect").showModal();
}
function refresh(toTop=false,push=false){
    const list=updateFilters();
    if(!list.includes(current))current=list[0];
    $("total").textContent=list.length+(list.length===1?" fiche":" fiches");
    $("results").innerHTML=list.map(itemButton).join("");
    if(current){
        if(current.g.discovery)mountDiscovery({item:current,esc,pointTitle,link,date});
        else mountSheet({g:current.g,item:current,meta,selectedField:fieldFilter,labels,types,pointTitle,price,link,proof});
    }else{
        const none=action==="remove"&&!entries.some(x=>x.action==="remove"&&x.kind===kind);
        $("detail").innerHTML=none?`<section class="empty"><h2>Aucun${kind==="spot"?" spot":" service"} proposé à la suppression</h2>
            <p>Aucune preuve explicite dans les dossiers actuels. Une panne, une fermeture temporaire ou une source absente ne suffisent pas.</p>
            <button data-registry>Consulter les retraits et fusions déjà enregistrés →</button></section>`:
            '<section class="empty"><h2>Aucune fiche pour ces critères</h2><p>Changez de filtre ou de rubrique.</p></section>';
    }
    const url=new URLSearchParams({section:action,cible:kind});
    if(action==="new"&&source)url.set("source",source);
    if(current)url.set("groupe",groupId(current));
    if(current?.kind==="service"){
        if(current.point)url.set("service",current.point.id);
        else url.set("nouveau",current.serviceType);
    }
    if(filter!=="all")url.set("type",filter);
    if(category)url.set("equipement",category);
    if(action==="fiabilite"&&level)url.set("niveau",level);
    if(action==="fiabilite"&&sort!=="asc")url.set("tri",sort);
    if(fieldFilter)url.set("champ",fieldFilter);
    if(decisionFilter)url.set("decision",decisionFilter);
    if(hostFilter)url.set("lieu",hostFilter);
    if($("query").value.trim())url.set("q",$("query").value.trim());
    const href="?"+url;
    history[push&&href!==location.search?"pushState":"replaceState"](null,"",href);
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
function openItem(x){
    if(!x)return;
    if(action==="fiabilite"&&x.point){
        x=entries.find(r=>r.reliability&&r.g===x.g&&r.kind===x.kind&&r.point.id===x.point.id)||x;
        level="";
    }
    action=x.action;kind=x.kind;current=x;
    if(x.g.discovery)source="datatourisme";
    else if(action!=="new"||source==="datatourisme")source="";
    extra=entries.includes(x)?null:x;
    filter="all";fieldFilter=decisionFilter=category=hostFilter="";$("query").value="";
    refresh(true,true);
    if(innerWidth<850)$("detail").scrollIntoView();
}
function existing(g,id){
    const s=g.services.find(s=>s.id===id);
    return entries.find(x=>x.g===g&&x.action==="edit"&&x.kind==="service"&&x.point.id===id)||
        (s?serviceView(g,s):null);
}
function restore(){
    const params=new URLSearchParams(location.search);
    const legacy=params.get("type");
    const id=Number(params.get("service"));
    const gid=Number(params.get("groupe"));
    const ref=Number(params.get("spot"));
    const candidate=params.get("nouveau");
    source=["datatourisme","web"].includes(params.get("source"))?params.get("source"):"";
    const g=groups.find(g=>g.info.groupe===gid)||entries.find(x=>x.g.discovery&&groupId(x)===gid)?.g||
        groups.find(g=>ref&&g.info.spot===ref)||
        groups.find(g=>params.has("document")&&g.docs.some(d=>Number(d.id)===Number(params.get("document"))));
    current=null;extra=null;
    action=Object.hasOwn(sections,params.get("section"))||params.get("section")==="unassigned"?params.get("section"):
        legacy==="delete"?"remove":candidate||legacy==="service"||legacy==="spot"?"new":id?"edit":g?parent(g).action:"edit";
    kind=params.get("cible")==="service"||id||candidate||legacy==="service"?"service":"spot";
    const oldPrice=params.get("tarifs"),field=oldPrice?"tarifs":params.get("champ"),decision=oldPrice||params.get("decision");
    fieldFilter=action!=="remove"&&Object.hasOwn(availableFields(),field)?field:"";
    decisionFilter=action!=="remove"&&Object.hasOwn(decisionFilters,decision)?decision:"";
    level=Object.hasOwn(levels,params.get("niveau"))?params.get("niveau"):"";
    sort=Object.hasOwn(sorts,params.get("tri"))?params.get("tri"):"asc";
    if(action==="fiabilite")fieldFilter=decisionFilter="";
    filter=action==="edit"&&["enrich","correct","conflict","review","restrict","confirm"].includes(legacy)?legacy:"all";
    category=kind==="service"&&action!=="remove"&&Object.hasOwn(types,params.get("equipement"))?params.get("equipement"):"";
    hostFilter=action==="new"&&kind==="service"&&Object.hasOwn(hosts,params.get("lieu"))?params.get("lieu"):"";
    $("query").value=params.get("q")??(ref?"spot "+ref:"");
    if(id&&action==="edit"){
        const owner=g||entries.find(x=>x.kind==="service"&&x.point?.id===id)?.g||groups.find(x=>x.services.some(s=>s.id===id));
        if(owner)current=existing(owner,id);
        if(current&&!entries.includes(current))extra=current;
        if(!current)$("query").value="service "+id;
    }else if(g){
        current=entries.find(x=>x.action===action&&x.kind===kind&&x.g===g&&(!candidate||x.serviceType===candidate)&&(!id||x.point?.id===id));
    }else if(action==="fiabilite"&&id){
        current=entries.find(x=>x.reliability&&x.kind==="service"&&x.point.id===id);
    }else if(!params.size)current=parent(groups.find(g=>g.info.groupe===168));
    const panel=location.hash==="#tarifs"?"moteur":location.hash.slice(1);
    refresh();
    if(current&&["ia","moteur","fiabilite","datatourisme"].includes(panel))$("detail").querySelector(`[data-panel="${panel}"]`)?.click();
    else if(current&&Object.hasOwn(titles,panel))$("detail").querySelector(`.price-choice[data-price="${panel}"]`)?.click();
    else if(legacy==="history"&&!gid)showRegistry();
}
function start(data){
    groups=data.groups;meta=data.meta;
    groups.forEach(index);
    groups.sort((a,b)=>b.rank-a.rank||a.info.nom.localeCompare(b.info.nom,"fr"));
    entries=proposals(groups);
    addReliability(entries,groups);
    entries.push(...discoveries(data.nouveautes_dt,fold));
    const production=meta.source==="production", captured=new Date(meta.date);
    const refreshStamp=()=>{
        const stale=production && Date.now()-captured.getTime()>35*60*1000;
        $("stamp").textContent=(production?"Production · ":"")+"Lecture seule · "+
            captured.toLocaleString("fr-FR",{dateStyle:"short",timeStyle:"short"})+
            (stale?" · Données à actualiser":"");
    };
    refreshStamp();
    if(production) setInterval(refreshStamp,60000);
    $("summary").textContent=groups.length+" dossiers · "+groups.reduce((n,g)=>n+g.docs.length,0)+" pages archivées"+
        (meta.datatourisme?.date?" · DATAtourisme · "+meta.datatourisme.rapproche+" correspondances, "+meta.datatourisme.piste+" pistes":"");
    function reset(){
        level="";sort="asc";if(action!=="new")source="";
        $("query").value="";filter="all";fieldFilter=decisionFilter=category=hostFilter="";current=extra=null;refresh(true,true);
    }
    $("filters").onclick=e=>{
        if(e.target.closest("[data-depart]"))return location.assign("?section=depart");
        if(e.target.closest("[data-explore]"))return location.assign("?section=exploration");
        if(e.target.closest("[data-coverage]"))return location.assign("?section=couverture");
        const b=e.target.closest("[data-action]");if(!b)return;
        action=b.dataset.action;
        if(action==="unassigned")kind="spot";
        reset();
    };
    $("facets").onclick=e=>{
        const b=e.target.closest("[data-kind]");if(!b)return;
        kind=b.dataset.kind;reset();
    };
    $("query").oninput=()=>{
        current=extra=null;
        const ref=/^(service|spot|g)\s*#?(\d+)$/i.exec($("query").value.trim());
        if(ref&&action!=="fiabilite"){
            const id=Number(ref[2]),target=ref[1].toLowerCase();
            if(target==="service"){
                const owner=entries.find(x=>x.kind==="service"&&x.point?.id===id)?.g||
                    groups.find(g=>g.services.some(s=>s.id===id));
                if(owner)current=existing(owner,id);
            }else{
                const g=groups.find(g=>(target==="g"?g.info.groupe:g.info.spot)===id);
                if(g)current=entries.find(x=>x.g===g&&x.action===action&&x.kind===kind&&target==="g")||parent(g);
            }
            if(current){
                action=current.action;kind=current.kind;filter="all";fieldFilter=decisionFilter=category=hostFilter="";
                if(!entries.includes(current))extra=current;
            }
        }
        refresh(true);
    };
    $("reset").onclick=()=>{source="";reset();};
    $("results").onclick=e=>{
        const b=e.target.closest("[data-index]");if(!b)return;
        current=entries[+b.dataset.index]||extra;
        refresh(true,true);
        if(innerWidth<850)$("detail").scrollIntoView();
    };
    $("detail").onclick=e=>{
        if(e.target.closest("[data-registry]"))return showRegistry();
        const other=e.target.closest("[data-dt-target]")?.dataset.dtTarget;
        if(other){
            const next=entries.find(x=>x.g===current.g&&(x.serviceType||"spot")===other);
            if(next)return openItem(next);
        }
        const candidate=e.target.closest("[data-candidate]");
        if(candidate)return openItem(current.candidates.find(c=>c.serviceType===candidate.dataset.candidate));
        const s=e.target.closest("[data-service]");
        if(s)return openItem(+s.dataset.service?existing(current.g,+s.dataset.service):parent(current.g));
    };
    $("inspect").addEventListener("click",e=>{
        const page=e.target.closest("[data-page]");
        if(page)readProof(page.dataset.page);
    });
    window.addEventListener("popstate",restore);
    restore();
}
async function readReview(){
    const r=await fetch("/api/vsf/revue");
    const data=await r.json();if(!r.ok)throw new Error(data.detail);
    return data;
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
const section=new URLSearchParams(location.search).get("section");
if(section==="depart"){
    const css=document.createElement("link");
    css.rel="stylesheet";css.href="/static/depart.css?v=1";document.head.append(css);
    import("./depart.js?v=1").then(m=>m.mount({esc,link}))
        .catch(()=>{$("summary").textContent="Comparaison indisponible";
            document.querySelector("main").innerHTML='<a href="?section=exploration">‹ Exploration</a><p role="alert">La comparaison attend une lecture de production valide. Actualisez la page.</p>';});
}else if(section==="exploration"){
    const css=document.createElement("link");
    css.rel="stylesheet";css.href="/static/exploration.css?v=6";document.head.append(css);
    import("./exploration.js?v=10").then(m=>m.mount({esc,link}))
        .catch(()=>{$("summary").textContent="Exploration indisponible";
            document.querySelector("main").innerHTML='<a href="?">‹ Découvertes</a><p role="alert">Bilan indisponible. Actualisez la page.</p>';});
}else if(section==="couverture"){
    const css=document.createElement("link");
    css.rel="stylesheet";css.href="/static/couverture.css?v=2";document.head.append(css);
    import("./couverture.js?v=6").then(m=>m.mount({esc,fold,link,readProof,pointTitle}))
        .catch(()=>{$("summary").textContent="Couverture indisponible. Actualisez la page.";});
}else{
    const css=document.createElement("link");
    css.rel="stylesheet";css.href="/static/maptiler.css";document.head.append(css);
    readReview().then(start).catch(e=>{$("summary").textContent="Revue indisponible · "+e.message;});
}
