const el=id=>document.getElementById(id);
const labels={name:"Nom",category:"Équipement",pricing:"Tarification",charge:"Montant",rate:"Forfait",height:"Hauteur",
    seasonal:"Saison",hours:"Horaires",gps:"Position",website:"Site",maxstay:"Durée",capacity:"Places",access:"Accès",
    restriction:"Restriction",project:"Projet",address:"Adresse",source:"Source",potable:"Potabilité"};
const states={all:"Tous",unmatched:"À créer",new:"Enrichissements",correction:"Corrections",conflict:"Contradictions",
    confirmed:"Confirmations",review:"À vérifier",incomplete:"Incomplets"};
const choices={conserver:"Confirmé",ajouter:"Ajouter",modifier:"Corriger",arbitrer:"À vérifier"};
const rawValue=v=>Array.isArray(v)?v.join(" · "):v&&typeof v==="object"?JSON.stringify(v):v;
const display=v=>({free:"Gratuit",paid:"Payant",included:"Inclus",unknown:"Inconnu",yes:"Oui",no:"Non"}[v]||rawValue(v));
const when=v=>new Date(v).toLocaleString("fr-FR",{timeZone:"Europe/Paris",dateStyle:"short",timeStyle:"short"});

export async function mount({esc,fold,link,types,pointTitle,date}){
    const r=await fetch("/api/vsf/revue?section=dossiers",{cache:"no-store"});
    if(!r.ok)throw Error();
    const {records,backend,date:stamp,zone,communes,collection}=await r.json();
    document.querySelector("main").id="unified";
    const byId=new Map(records.map(p=>[p.id,p]));
    const title=p=>p.kind==="service"?[types[p.type]||p.type,p.host||p.name].filter((v,i,a)=>v&&a.indexOf(v)===i).join(" · "):p.name;
    const caption=p=>p.state==="known"?"VSF #"+p.vsf:p.state==="review"?"À vérifier":"Création à vérifier";
    const option=(options)=>Object.entries(options).map(([v,n])=>`<option value="${esc(v)}">${esc(n)}</option>`).join("");
    const params=new URLSearchParams(location.search);
    let active=Object.hasOwn(states,params.get("etat"))?params.get("etat"):"all",chosen=params.get("fiche");
    const showRun=["exploration","depart"].includes(params.get("section"));
    el("summary").textContent=records.filter(p=>p.kind==="spot").length+" spots · "+records.filter(p=>p.kind==="service").length+" services · 3 communes";
    el("stamp").textContent="VSF en lecture seule · "+when(stamp);
    el("facets").innerHTML=`<select id="city" aria-label="Commune">${option({"":"3 communes",...communes})}</select>
        <select id="kind" aria-label="Nature">${option({"":"Spots et services",spot:"Spots",service:"Services"})}</select>
        <select id="type" aria-label="Type de service">${option({"":"Équipement",...types})}</select>
        <button id="collect" type="button">Collecte</button><a href="?section=edit">Dossiers de référence →</a>`;
    if(!zone)el("facets").insertAdjacentHTML("afterend",'<p class="notice">Relevé de zone partiel. Les absences sont à vérifier.</p>');
    for(const k of ["city","kind","type"]){
        const selected=params.get(({city:"commune",kind:"cible",type:"equipement"})[k]);
        if(selected&&[...el(k).options].some(o=>o.value===selected))el(k).value=selected;
    }
    el("query").value=params.get("q")||"";
    const button=p=>`<button data-open="${esc(p.id)}">${esc(title(p))} →</button>`;
    const list=records.slice().sort((a,b)=>a.city.localeCompare(b.city,"fr")||
        a.kind.localeCompare(b.kind)*-1||title(a).localeCompare(title(b),"fr"));
    function detail(p){
        if(!p){el("detail").innerHTML='<section class="empty">Aucun dossier pour ces critères.</section>';return;}
        const others=records.filter(o=>o.parent===p.id||p.parent===o.id);
        const facts=new Map();
        for(const f of p.proofs){
            if(!facts.has(f.field))facts.set(f.field,[]);
            facts.get(f.field).push(f);
        }
        const keys=new Set([...Object.keys(p.decisions),...facts.keys()]);
        const rows=[...keys].map(field=>{
            const d=p.decisions[field],proofs=facts.get(field)||[];
            const values=[...new Set((d?.valeurs||[]).map(v=>display(v.valeur)).concat(proofs.map(f=>display(f.value))))];
            const current=d?.actuel??(field==="name"&&p.vsf?p.name:null);
            const summary=values.map(v=>esc(v)).join(" · ");
            const content=proofs.map(f=>`<div class="ds-proof">${link(f.url,f.url.startsWith("/api/vsf/")?"DATAtourisme":"")}
                <small>${f.date?esc(date(f.date)):""}${f.page?" · p. "+esc(f.page):""}</small>
                ${f.excerpt?`<p>« ${esc(f.excerpt)} »</p>`:""}${f.issue?`<p>${esc(f.issue)}</p>`:""}</div>`).join("");
            return `<div class="ds-field"><div class="ds-line"><strong>${esc(labels[field]||field)}</strong><small>${esc(choices[d?.action]||"Observation")}</small></div>
                <div class="ds-compare"><div><small>VSF</small>${current==null?(p.vsf?"Non lu ou vide":"—"):esc(display(current))}</div>
                <div><small>Sources</small>${summary||"—"}</div></div>
                ${d?.motif?`<p>${esc(d.motif)}</p>`:""}
                ${content?`<details><summary>Voir les preuves (${proofs.length})</summary>${content}</details>`:""}</div>`;
        }).join("");
        const neighbors=(p.matches||[]).map(m=>byId.get(m.kind+"-"+m.id)).filter(o=>o&&o!==p);
        el("detail").innerHTML=`<section class="ds-sheet">
            <div class="ds-line"><small>${esc(p.city)} · ${p.kind==="spot"?"Spot":"Service"}</small><b class="ds-state">${esc(caption(p))}</b></div>
            <h2>${esc(title(p))}</h2>
            <p>${p.vsf?pointTitle({...p,id:p.vsf})+" · ":""}${p.score!=null?"Fiabilité "+esc(p.score)+"/100 · ":""}
            ${p.lat!=null?((p.kind==="service"&&!p.vsf?"GPS du lieu, équipement à localiser · ":"")+p.lat.toFixed(5)+", "+p.lon.toFixed(5)):"Sans coordonnées"}</p>
            ${p.reason?`<p>${esc(p.reason)}</p>`:""}
            ${p.partial?'<p class="notice">Lecture VSF partielle. Vérifier les champs non lus avant toute décision.</p>':""}
            ${p.spread>100?`<p class="notice">Les positions des sources divergent de ${esc(p.spread)} m. Regroupement à confirmer.</p>`:""}
            ${neighbors.length?`<div class="ds-links">À comparer ${neighbors.map(button).join("")}</div>`:""}
            ${others.length?`<div class="ds-links">${others.map(button).join("")}</div>`:""}
            <div class="ds-links">${p.groups.map(g=>`<a href="?groupe=${encodeURIComponent(g)}${p.kind==="service"?"&amp;service="+encodeURIComponent(p.vsf):""}">Détail G${esc(g)} · Carte et décisions →</a>`).join("")}
            ${backend!=="cache"&&p.lat!=null?'<button id="nearby">Rechercher à 500 m</button>':""}</div>
            <div class="ds-links" id="neighbors"></div>
            ${rows||'<p class="notice">Aucune information attribuée à cette fiche pour le moment.</p>'}
            </section>`;
        if(el("nearby"))el("nearby").onclick=async()=>{
            const panel=el("neighbors");
            panel.textContent="Recherche…";
            try{
                const res=await fetch("/api/search?"+new URLSearchParams({family:"dossier",lat:p.lat,lon:p.lon,radius:500,limit:100}));
                if(!res.ok)throw Error();
                panel.innerHTML=(await res.json()).hits.filter(o=>o.id!==p.id).map(o=>button(o)+" "+Math.round(o.distance_m)+" m").join(" ")||"Aucun voisin dans le relevé.";
            }catch{panel.textContent="Recherche géographique indisponible.";}
        };
    }
    function render(scroll=false){
        const q=fold(el("query").value.trim()),city=el("city").value,kind=el("kind").value,type=el("type").value;
        const pool=list.filter(p=>(!city||p.slug===city)&&(!kind||p.kind===kind)&&(!type||p.type===type)
            &&q.split(/\s+/).every(t=>fold([title(p),p.name,p.city,p.id,p.keywords,p.kind,p.host].join(" ")).includes(t)));
        const has=(p,state)=>state==="all"||p.statuses.includes(state);
        el("filters").innerHTML=Object.entries(states).map(([s,label])=>`<button data-state="${s}" aria-pressed="${s===active}">${label} <b>${pool.filter(p=>has(p,s)).length}</b></button>`).join("")+
            '<a href="?section=remove">Suppressions</a>';
        const filtered=pool.filter(p=>has(p,active));
        const current=filtered.find(p=>p.id===chosen)||filtered[0];
        chosen=current?.id;
        el("total").textContent=filtered.length+" dossier"+(filtered.length>1?"s":"");
        el("results").innerHTML=filtered.map(p=>`<button class="result" data-open="${esc(p.id)}" aria-pressed="${current===p}">
            <small>${esc(p.city)} · ${p.kind==="spot"?"Spot":"Service"}</small>
            <b>${esc(title(p))}</b><span>${esc(caption(p))}</span></button>`).join("");
        detail(current);
        const url=new URLSearchParams();
        for(const [k,v] of Object.entries({fiche:chosen,commune:city,cible:kind,equipement:type,etat:active==="all"?"":active,q:el("query").value}))if(v)url.set(k,v);
        history.replaceState(null,"","?"+url);
        el("detail").scrollTop=0;
        if(scroll&&innerWidth<850)el("detail").scrollIntoView();
    }
    function reset(){
        for(const id of ["query","city","type","kind"])el(id).value="";
        active="all";chosen=null;
    }
    el("reset").onclick=()=>{reset();render();};
    el("filters").onclick=e=>{
        const target=e.target.closest("[data-state]");
        if(target){active=target.dataset.state;chosen=null;render();}
    };
    el("query").oninput=()=>render();
    for(const id of ["city","kind","type"])el(id).onchange=()=>{
        if(id==="kind"&&el(id).value==="spot")el("type").value="";
        if(id==="type"&&el(id).value)el("kind").value="service";
        chosen=null;render();
    };
    for(const id of ["detail","results"])el(id).onclick=e=>{
        const btn=e.target.closest("[data-open]");
        if(btn){if(id==="detail")reset();chosen=btn.dataset.open;render(true);}
    };
    el("collect").onclick=()=>{
        const t=collection.total;
        el("inspect-title").textContent="Collecte manuelle";
        el("inspect-body").innerHTML=`<p>Source des dossiers · ${esc(backend==="cache"?"Cache privé, PostGIS en attente":backend)}</p>
           <h3>Dernier essai web · ${when(collection.date)}</h3>
           <p>${t.documents} documents · ${t.discovered} URL supplémentaires · ${t.pending} en attente</p>
           <p>${(t.traffic/1e6).toFixed(1)} Mo reçus · ${Math.round(t.retainedBytes/1000)} ko de journal hors index</p>
           <details><summary>Voir les domaines</summary>${collection.sites.map(s=>`<p>${link(s.seed)} · ${s.documents} documents</p>`).join("")}</details>
           <p>La collecte se lance sur le poste documentaire. Le serveur lit les résultats publiés.</p>
           <label>Durée en minutes <input id="minutes" type="number" min="1" value="10"></label>
           <button id="copy-run">Copier la demande</button><p id="run-text" role="status"></p>
           <p><a download href="/api/vsf/revue?section=status.txt">Bilan des apports VSF ↓</a></p>`;
        el("copy-run").onclick=async()=>{
            const n=el("minutes").valueAsNumber;
            if(!Number.isSafeInteger(n)||n<1){el("run-text").textContent="Saisir une durée entière positive.";return;}
            const message="Lance une collecte manuelle Discovery de "+n+" minutes sur Pléhédel, Lanloup et Paimpol avec le plafond de stockage existant. Publie les faits extraits dans Découvertes et donne-moi le bilan.";
            try{await navigator.clipboard.writeText(message);el("run-text").textContent="Demande copiée. À transmettre dans ChatGPT pour lancer la collecte.";}
            catch{el("run-text").textContent=message;}
        };
        el("inspect").showModal();
    };
    render();
    if(showRun)el("collect").click();
}
