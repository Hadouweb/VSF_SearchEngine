import {research} from "./recherche-web.js?v=1";
import {serviceTypes} from "./propositions.js";
import {titleFor} from "./tarifs.js?v=mairies1";

const names={osm:"OpenStreetMap",dt:"DATAtourisme",web:"Web",none:"Sans preuve"};
const levels={fiable:"Fiable",probable:"Probable",documenter:"À documenter",
    contradictoire:"Contradictoire",suppression:"Retrait à vérifier"};
const actions={ajouter:"Ajouter",modifier:"Modifier",conserver:"Conserver",arbitrer:"À vérifier"};
const day=x=>x?new Date(x).toLocaleDateString("fr-FR"):"date inconnue";
const dateTime=x=>new Date(x).toLocaleString("fr-FR",{dateStyle:"short",timeStyle:"short"});
const key=p=>p.kind+"-"+p.id;
const category=p=>serviceTypes[p.type]||p.type;
const title=p=>p.name||category(p);
const channels=p=>new Set(p.sources.filter(s=>s.fiable).map(s=>s.channel));
const needs=p=>p.niveau!=="fiable"||Object.values(p.decisions).some(d=>d.action==="arbitrer");
const bySource=(p,s)=>!s||(s==="none"?!channels(p).size:channels(p).has(s));
const el=id=>document.getElementById(id);

function map(contours,rows){
    const paths=contours.flat();
    const points=paths.flat(2);
    const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
    const west=Math.min(...xs),north=Math.max(...ys);
    const width=(Math.max(...xs)-west)*0.66,height=north-Math.min(...ys);
    const scale=Math.min(152/width,103/height);
    const x=v=>(85+((v-west)*.66-width/2)*scale).toFixed(2);
    const y=v=>(60+(north-v-height/2)*scale).toFixed(2);
    return `<svg viewBox="0 0 170 120" aria-hidden="true">
        ${paths.map(poly=>`<path fill-rule="evenodd" d="${poly.map(ring=>"M"+ring.map(([a,b])=>x(a)+","+y(b)).join("L")+"Z").join("")}"/>`).join("")}
        ${rows.map(p=>`<circle cx="${x(p.lon)}" cy="${y(p.lat)}" r="2" fill="${channels(p).size?"#b6f5c2":"#ffc779"}"/>`).join("")}
    </svg>`;
}

export async function mount({esc,fold,link,readProof,pointTitle}){
    const main=document.querySelector("main");
    document.title="Couverture · VanSpot Finder";
    document.querySelector("h1").textContent="Couverture";
    el("summary").textContent="Côtes-d’Armor";
    main.id="coverage";
    main.innerHTML='<a href="/vsf/revue">‹ Découvertes</a><p role="status">Constitution des dossiers…</p>';
    const r=await fetch("/api/vsf/revue?section=couverture",{cache:"no-store"});
    if(!r.ok)throw Error();
    const data=await r.json();
    if(!data.records)throw Error();
    const {communes,records}=data;
    const params=new URLSearchParams(location.search);
    const read=(k,options)=>Object.hasOwn(options,params.get(k))?params.get(k):"";
    let city=read("commune",communes),kind=read("cible",{spot:1,service:1});
    let source=read("source",names),level=read("niveau",{...levels,recherche:1});
    const stamp=()=>el("stamp").textContent="Lecture seule · "+dateTime(data.date)+
        (Date.now()-new Date(data.date).getTime()>35*60000?" · À actualiser":"");
    stamp();setInterval(stamp,60000);
    main.innerHTML=`<div class="cv-line"><a href="/vsf/revue">‹ Découvertes</a>
        <a href="?section=exploration">Exploration</a><button id="cv-refresh">Actualiser ↻</button></div>
        <div id="cv-cities" class="cv-tabs"></div>
        ${!data.zone?'<p class="cv-warning">Relevé de zone en attente. Seules les fiches des dossiers existants et de leur voisinage sont disponibles. Actualisez après la prochaine lecture VSF.</p>':""}
        ${!data.web?'<p class="cv-warning">Corpus Web indisponible. Seules les preuves déjà rattachées sont utilisées.</p>':""}
        <div id="cv-stats"></div>
        <details class="cv-audit" id="cv-communes" ${params.has("stats")?"open":""}>
            <summary>Dossiers par commune</summary><div id="cv-totals"></div>
            <button type="button" id="cv-copy">Copier les statistiques</button><p id="cv-report"></p>
        </details>
        <details class="cv-audit" id="cv-internet" ${params.has("internet")?"open":""}>
            <summary><span id="cv-web-label">Pistes Internet</span><small id="cv-web-state" role="status"></small></summary>
            <button type="button" id="cv-local">Compléter depuis ce navigateur</button><div id="cv-web-results"></div>
        </details>
        <details class="cv-method"><summary>Périmètre et dates des sources</summary>
        <p>Un dossier par fiche VSF lue dans les limites de la commune, même sans preuve. La zone couvre les spots, l’eau, les vidanges, les douches, les toilettes, l’électricité et les tables de pique-nique. Les autres services ne sont visibles que dans le relevé détaillé.</p>
        <p>Un point vert a une preuve retenue, un point orange reste sans preuve. Plusieurs sources peuvent concerner une fiche. Une piste seule ne compte pas. Une preuve peut confirmer le lieu sans confirmer l’accès en van.</p>
        <p>VSF · ${dateTime(data.date)} · OSM · ${day(data.osm)} · DATAtourisme · ${day(data.dt)}. Les documents Web sont datés dans chaque dossier. Contours communaux · API Découpage administratif, Licence Ouverte 2.0.</p></details>
        <div id="cv-kinds" class="cv-tabs"></div>
        <div class="cv-search"><input type="search" id="cv-q" placeholder="Nom, type ou identifiant" aria-label="Rechercher une fiche">
        <select id="cv-level" aria-label="Filtrer par fiabilité"></select></div>
        <div class="cv-line"><b id="cv-count" aria-live="polite"></b><button id="cv-reset">Réinitialiser</button></div>
        <div id="cv-list"></div>
        <dialog id="cv-sheet" aria-labelledby="cv-name"></dialog>`;
    const q=el("cv-q"),modal=el("cv-sheet");
    q.value=params.get("q")||"";
    let internet={}, selected=null;
    const online=p=>`<div class="cv-link">${link(p.url,p.title)}
        <small>${esc(new URL(p.url).hostname.replace(/^www\./,""))} · ${day(p.checked||p.date||data.internet.date)}</small>
        ${p.reason?`<p>${esc(p.reason)}</p>`:""}
        ${p.query?`<small>Recherche « ${esc(p.query)} »</small>`:""}</div>`;
    function webPanel(){
        const selectedCities=Object.keys(internet).filter(k=>!city||k===city);
        const states=selectedCities.map(k=>internet[k]);
        const pages=states.flatMap(s=>s.pages);
        const count=new Set(pages.map(p=>p.url)).size;
        const pending=states.some(s=>s.done<s.jobs);
        const partial=states.some(s=>s.errors);
        const message=!states.some(s=>s.jobs)?"Catalogue du pilote":pending?"Recherche en cours…":partial?"Recherche partielle":"Recherche terminée";
        el("cv-web-label").textContent="Pistes Internet · "+count+" URL";
        el("cv-web-state").textContent=message;
        el("cv-web-results").innerHTML=`<p>Liens à vérifier, sans effet sur la confiance. La recherche complémentaire est manuelle, hors budget du collecteur. Elle interroge les sites locaux depuis ce navigateur et garde les réponses 24 h. Dernière collecte du pilote le ${day(data.internet.date)}.</p>
            ${partial?"<p>Au moins une recherche n’a pas abouti. Les autres résultats restent disponibles.</p>":""}
            ${selectedCities.map(slug=>{
                const state=internet[slug];
                const spots=records.filter(p=>p.kind==="spot"&&p.slug===slug);
                return `<h3>${esc(communes[slug])} · ${state.pages.length} URL</h3>
                <small>${spots.filter(p=>p.urls.length).length} spot(s) avec piste sur ${spots.length}${state.jobs?" · "+(state.done-state.errors)+"/"+state.jobs+" recherches abouties":""}</small>
                ${state.pages.map(page=>{
                    const matches=spots.filter(p=>p.urls.some(item=>item.url===page.url));
                    return online(page)+(matches.length?`<div class="cv-links">${matches.map(p=>`<button data-open="${key(p)}">${esc(title(p))} #${p.id} →</button>`).join("")}</div>`:"<small>Piste communale, sans attribution à un spot.</small>");
                }).join("")}`;
            }).join("")}`;
        if(selected&&el("cv-spot-web")){
            el("cv-spot-web").innerHTML=selected.urls.length?`<h3>Pistes Internet · ${selected.urls.length}</h3>
                <p>Identité et conditions d’accès à vérifier. Ces liens ne modifient pas le score.</p>
                ${selected.urls.map(online).join("")}`:"";
        }
    }
    const stats=Object.entries(data.stats.communes).map(([k,n])=>[communes[k],n.spot,n.service]);
    el("cv-totals").innerHTML=`<table><thead><tr><th>Commune</th><th>Spots</th><th>Services</th></tr></thead>
        <tbody>${stats.map(([city,s,v])=>`<tr><th>${esc(city)}</th><td>${s}</td><td>${v}</td></tr>`).join("")}</tbody></table>
        <small>Dossiers distincts, même sans preuve · ${dateTime(data.stats.date)}${data.stats.zone?"":" · Relevé partiel"}</small>`;
    el("cv-copy").onclick=async()=>{
        const report=["Discovery · "+dateTime(data.stats.date)+(data.stats.zone?"":" · Relevé partiel"),
            ...stats.map(([name,spots,services])=>name+" · "+spots+" spots · "+services+" services")].join("\n");
        try{await navigator.clipboard.writeText(report);el("cv-copy").textContent="Copié";}
        catch{el("cv-copy").textContent="Copie indisponible";el("cv-report").textContent=report;}
    };

    function save(id=""){
        const url=new URLSearchParams({section:"couverture"});
        for(const [k,v] of Object.entries({commune:city,cible:kind,source,niveau:level,q:q.value,fiche:id}))
            if(v)url.set(k,v);
        if(el("cv-communes").open)url.set("stats","1");
        if(el("cv-internet").open)url.set("internet","1");
        history.replaceState(null,"","?"+url);
    }
    const button=(field,id,label,selected)=>`<button data-${field}="${id}" aria-pressed="${selected}">${label}</button>`;
    function draw(){
        const area=records.filter(p=>!city||p.slug===city);
        const pool=area.filter(p=>!kind||p.kind===kind);
        const covered=pool.filter(p=>channels(p).size).length;
        const percent=pool.length?Math.round(100*covered/pool.length):null;
        el("cv-cities").innerHTML=Object.entries({"":"Toutes",...communes})
            .map(([k,v])=>button("city",k,esc(v),city===k)).join("");
        el("cv-kinds").innerHTML=Object.entries({"":"Tout",spot:"Spots",service:"Services"})
            .map(([k,v])=>button("kind",k,v+" · "+area.filter(p=>!k||p.kind===k).length,kind===k)).join("");
        el("cv-stats").innerHTML=`<div class="cv-banner"><div><small>${esc(communes[city]||"3 communes")} · ${pool.length} dossier${pool.length!==1?"s":""}</small>
            <strong>${percent===null?"—":percent+" %"}</strong>
            <span>${covered} sur ${pool.length} avec preuve</span></div>
            ${map(city?[data.contours[city]]:Object.values(data.contours),pool)}</div>
            <div class="cv-sources">${Object.entries(names).map(([k,v])=>button("source",k,
                "<b>"+pool.filter(p=>bySource(p,k)).length+"</b>"+(k==="osm"?"OSM":v),source===k)).join("")}</div>`;
        const base=pool.filter(p=>bySource(p,source));
        const score=(p,k)=>!k||(k==="recherche"?needs(p):p.niveau===k);
        el("cv-level").innerHTML=Object.entries({"":"Toute fiabilité",recherche:"Recherche utile",...levels})
            .map(([k,v])=>`<option value="${k}" ${k===level?"selected":""}>${v} (${base.filter(p=>score(p,k)).length})</option>`).join("");
        const text=fold(q.value.trim());
        const list=base.filter(p=>score(p,level)&&fold([p.name,p.id,category(p),communes[p.slug]].join(" ")).includes(text))
            .sort((a,b)=>a.score-b.score||title(a).localeCompare(title(b),"fr"));
        el("cv-count").textContent=list.length+" fiche"+(list.length!==1?"s":"")+(source?" · "+names[source]:"");
        el("cv-list").innerHTML=list.map(p=>`<button class="cv-row" data-open="${key(p)}">
            <span class="cv-info"><small>${esc(communes[p.slug])} · ${p.kind==="spot"?"Spot":"Service"} #${p.id}</small>
            <b>${esc(title(p))}</b><span>${p.name?esc(category(p))+" · ":""}${[...channels(p)].map(s=>s==="osm"?"OSM":names[s]).join(" + ")||"Sans preuve"}</span></span>
            <span class="cv-grade"><b>${p.score}<small>/100</small></b><span class="trust-tag ${p.niveau}">${levels[p.niveau]}</span></span>
            </button>`).join("")||'<p class="cv-empty">Aucune fiche pour cette sélection.</p>';
        webPanel();
        save();
    }
    function open(id){
        const p=records.find(p=>key(p)===id);
        if(!p)return;
        const nearby=records.filter(a=>p.kind==="spot"?a.kind==="service"&&a.owner===p.id:a.kind==="spot"&&a.id===p.owner);
        const values=x=>esc(({paid:"Payant",free:"Gratuit",unknown:"Inconnu",customers:"Réservé aux clients",public:"Public"})[x]??x);
        const proof=s=>`<div class="cv-proof"><b>${names[s.channel]||"Piste"} · ${esc(s.ref||"Web")}</b>
            <small> · ${day(s.date)}</small><p>${esc(s.motif)}</p><blockquote>${esc(s.extrait)}</blockquote>
            ${link(s.url,s.channel==="dt"?"Fiche source":"Ouvrir la source")}
            ${/^D\d+$/.test(s.ref)?`<button data-doc="${s.ref.slice(1)}">Lire le document</button>`:""}</div>`;
        const decisions=Object.entries(p.decisions);
        modal.innerHTML=`<form method="dialog" class="cv-line"><b>${esc(communes[p.slug])} · ${p.kind==="spot"?"Spot":"Service"} #${p.id}</b><button>Fermer ×</button></form>
            <h2 id="cv-name">${esc(title(p))}</h2><p>${esc(category(p))} · ${p.lat.toFixed(5)}, ${p.lon.toFixed(5)}</p>
            <div class="cv-links">${pointTitle({...p,name:"Fiche VSF"})}
            ${link("https://www.openstreetmap.org/?mlat="+p.lat+"&mlon="+p.lon+"#map=18/"+p.lat+"/"+p.lon,"Carte")}
            ${p.groups.map(g=>`<a href="?groupe=${g}${p.kind==="service"?"&service="+p.id:""}">Revue G${g} →</a>`).join("")}</div>
            <div class="cv-risk"><b>${levels[p.niveau]} · ${p.score}/100</b>
            <p>${esc(p.alerte||p.motif)}</p>${p.alerte?"<p>"+esc(p.motif)+"</p>":""}
            <details><summary>Calcul de la fiabilité</summary>
            ${Object.entries({osm:"OSM",web:"Web et tourisme",usage:"Usage",confirmation:"Confirmation",actualite:"Fraîcheur"}).map(([k,v])=>v+" +"+p.detail[k]).join(" · ")} · Pénalité −${p.penalite}</details></div>
            ${nearby.length?`<h3>${p.kind==="spot"?"Services rattachés":"Spot de rattachement"}</h3><div class="cv-links">${nearby.map(a=>`<button data-open="${key(a)}">${esc(title(a))} #${a.id} →</button>`).join("")}</div>`:""}
            ${p.contributions?.length?`<h3>Apports d’Exploration</h3>
            ${p.contributions.map(f=>`<details class="cv-choice cv-impact"><summary>${esc(titleFor(f.field,p.kind))} · ${esc(f.label)}</summary>
                <p><b>${values(f.value)}</b> · ${day(f.date)} · ${esc(f.ref)}</p>
                ${Number.isFinite(f.confidence)?`<p>Score de la preuve · ${Number(f.confidence)} points</p>`:""}
                <blockquote>${esc(f.excerpt)}</blockquote>
                ${f.sha256?`<details><summary>Empreinte du document</summary><small style="overflow-wrap:anywhere">SHA-256 · ${esc(f.sha256)}</small></details>`:""}
                <p>${esc(f.reason)}</p>${link(f.page?f.url+"#page="+Number(f.page):f.url,f.page?"Lire la page "+Number(f.page):"Lire la source")}</details>`).join("")}`:""}
            <div id="cv-spot-web"></div>
            <h3>Décisions par champ</h3>${p.partial?"<p>Relevé de zone limité. Les tarifs et horaires actuels ne sont pas lus.</p>":""}
            ${decisions.map(([field,d])=>`<details class="cv-choice"><summary>${esc(titleFor(field,p.kind))} · ${actions[d.action]}</summary>
            <p>${esc(d.motif)}</p>${d.actuel!=null?"<p>VSF · "+values(d.actuel)+"</p>":""}
            ${d.valeurs.map(v=>`<p><b>${values(v.valeur)}</b> · ${v.score}/100 · ${esc(v.refs.join(", "))}</p>`).join("")}</details>`).join("")||"<p>Aucune valeur comparable.</p>"}
            <h3>Preuves retenues</h3>${p.sources.filter(s=>s.fiable).map(proof).join("")||"<p>Aucune preuve retenue. L’absence de preuve ne justifie aucun retrait.</p>"}
            ${p.pistes.length||p.sources.some(s=>!s.fiable)?"<h3>Pistes à vérifier</h3>"+p.sources.filter(s=>!s.fiable).concat(p.pistes).map(proof).join(""):""}`;
        selected=p;webPanel();save(id);
        if(!modal.open)modal.showModal();
        modal.scrollTop=0;
    }
    modal.onclose=()=>{selected=null;save();};
    for(const id of ["cv-internet","cv-communes"])el(id).ontoggle=()=>save(selected?key(selected):"");
    main.onclick=e=>{
        const b=e.target.closest("button");if(!b)return;
        const d=b.dataset;
        if(d.open)return open(d.open);
        if(d.doc)return readProof(d.doc);
        if(b.id==="cv-refresh")return location.reload();
        if("city" in d)city=d.city;
        else if("kind" in d)kind=d.kind;
        else if("source" in d)source=d.source===source?"":d.source;
        else if(b.id==="cv-reset")kind=source=level=q.value="";
        else return;
        draw();
    };
    q.oninput=draw;
    el("cv-level").onchange=e=>{level=e.target.value;draw();};
    draw();
    for(const slug of Object.keys(communes)){
        internet[slug]={pages:data.internet.pages.filter(p=>p.slug===slug),jobs:0,done:0,errors:0};
    }
    webPanel();
    el("cv-local").onclick=async e=>{
        e.target.hidden=true;
        try{await research(data,states=>{internet=states;webPanel();});}
        catch{el("cv-web-state").textContent="Recherche interrompue";}
    };
    if(params.get("fiche"))open(params.get("fiche"));
}
