const el=id=>document.getElementById(id);
const fmt=n=>n.toLocaleString("fr-FR",{maximumFractionDigits:2});
const date=s=>new Date(s).toLocaleString("fr-FR",{dateStyle:"short",timeStyle:"short",timeZone:"Europe/Paris"});
const size=n=>n>=1e9?fmt(n/1e9)+" Go":n>=1e6?fmt(n/1e6)+" Mo":n>=1000?fmt(n/1000)+" ko":n+" o";
const elapsed=value=>{
    const secs=Math.max(0,Math.floor(value));
    return [Math.floor(secs/3600),Math.floor(secs%3600/60),secs%60].map(n=>String(n).padStart(2,"0")).join(":");
};
const host=p=>new URL(p.url).hostname;
const count=(n,label)=>fmt(n)+" "+label+(n>1?"s":"");
const spots=rows=>new Set(rows.flatMap(r=>r.spots.map(p=>p.id))).size;
const gauge=(title,value,max,format=fmt)=>`<div class="ex-gauge"><div class="ex-line"><b>${title}</b>
    <span>${format(value)} / ${format(max)}</span></div>
    <progress aria-label="${title}" max="${max}" value="${value}"></progress></div>`;

function retained(x){
    const journal=x.retention;
    if(!journal)return "";
    const m=journal.modes;
    const trial=x.trial;
    const facts=(m.facts||0)+(m.proof||0);
    const total=Object.values(m).reduce((a,b)=>a+b,0);
    const rows=[["Adresses contrôlées",total],["Avec faits et preuves",facts],
        ["Extrait seul",m.excerpt||0],["Sans information utile",m.metadata||0],["À relire",m.retry||0]];
    const saving=trial?.baselineBytes>0?100*(1-trial.bytesOnDisk/trial.baselineBytes):null;
    return `<section id="stockage"><h2>Stockage du pilote</h2>
        ${gauge("Espace occupé",x.storage,x.limits.storage,size)}
        <table class="ex-breakdown"><tbody>${rows.map(([name,value])=>`<tr><th scope="row">${name}</th><td>${fmt(value)}</td></tr>`).join("")}</tbody></table>
        <p>Pour les pages sans information utile, le collecteur garde l’adresse, la date et l’empreinte. Les liens restent explorés.</p>
        <p>Journal de conservation · ${size(journal.bytes)}<br>Originaux compressés · ${size(x.archives.html+x.archives.pdf)}<br>Fichiers temporaires · ${size(journal.temporaryBytes)}</p>
        <p>Le total inclut les files de reprise. Alerte à ${x.limits.warning} % du plafond.</p>
        ${trial?`<details open id="mesure"><summary>Essai sur ${fmt(trial.hosts)} sites · ${fmt(trial.minutes)} min</summary>
            <p>${date(trial.date)} · Paris · Essai isolé sur le poste Cloud</p>
            <p><b>${fmt(trial.documents)} documents lus · ${fmt(trial.documents/trial.windowSeconds)} par seconde</b><br>
            ${fmt(trial.html)} pages HTML et ${fmt(trial.pdf)} PDF · ${count(trial.errors,"erreur")}</p>
            <p>${fmt(trial.withFacts)} documents ont fourni ${count(trial.facts,"observation")}. Plusieurs observations peuvent concerner un même dossier.</p>
            <p>Originaux compressés · ${size(trial.baselineBytes)}<br>Conservation sélective · ${size(trial.bytesOnDisk)} avec les journaux
            ${saving>0?`<br><b>${fmt(saving)} % d’espace économisé</b>`:""}</p>
            <p>Les résultats de cet essai sont séparés du catalogue du pilote.</p></details>`:""}
        </section>`;
}

function municipal(report,esc){
    if(!report)return "";
    const names={"plehedel.fr":"Pléhédel","www.lanloup.bzh":"Lanloup","www.ville-paimpol.fr":"Paimpol"};
    return `<section id="mairies">
        <h2>Exploration des mairies</h2>
        <p><a href="?section=exploration&sources=mairies#dossiers">Bilan des dossiers par mairie →</a></p>
        <p>Dernier passage le ${date(report.date)} · Paris</p>
        <p>La progression porte sur les pages et PDF découverts. Elle peut baisser quand de nouveaux liens apparaissent.</p>
        ${Object.entries(report.sites).map(([domain,s])=>{
            const percent=s.found?Math.min(s.read===s.found?100:99,Math.round(100*s.read/s.found)):null;
            return `<div class="ex-town">
                <div class="ex-line"><b>${esc(names[domain]||domain)}</b><strong>${percent===null?"Inventaire en attente":percent+" %"}</strong></div>
                <progress aria-label="Progression de ${esc(names[domain]||domain)}" max="${Math.max(1,s.found)}" value="${s.read}"></progress>
                <div class="ex-line"><span>${s.read} / ${s.found} lus</span><span>${s.pending} en attente</span></div>
                <p>${esc(s.stop)} · ${count(s.sessionRequests,"requête")}${s.failed?" · "+count(s.failed,"échec"):""}</p>
                ${s.extraction?`<p><b>${count(s.extraction.observations,"observation")}</b> dans ${count(s.extraction.withFacts,"document")} sur ${s.extraction.processed} traités · ${s.extraction.context} hors comparaison</p>`:""}
                <details><summary>Détail du passage</summary>
                    <p>${s.html} pages HTML et ${s.pdf} PDF analysés · ${s.maps} plans lus · ${s.unchanged} fichiers inchangés</p>
                    <p>${s.mapPending} plans en attente · ${s.mapErrors} plans indisponibles · ${s.failed} documents en échec · ${s.ocr} scans lus par reconnaissance de caractères · ${s.scanned} PDF sans texte exploitable</p>
                    <p>Cycle ${s.cycle} · ${s.stop==="Fin de file"?"La prochaine collecte vérifiera les changements et réessaiera les échecs.":"La prochaine collecte manuelle reprend la file enregistrée."}</p>
                </details>
                ${s.relevant?`<button data-town-host="${esc(domain)}">Voir les pistes du cycle (${s.relevant}) →</button>`:"<small>Aucune piste retenue pour ce cycle.</small>"}
            </div>`;
        }).join("")}
    </section>`;
}

function impact(a){
    if(!a)return "";
    return `<div class="ex-impact"><b>${count(a.files,"dossier")} · ${count(a.spots,"spot")} et ${count(a.services,"service")}</b>
        <p>${fmt(a.new)+(a.new>1?" ajouts proposés":" ajout proposé")} · ${count(a.confirmed,"confirmation")} · ${count(a.conflict,"contradiction")} · ${count(a.correction,"correction")} · ${fmt(a.review)} à vérifier</p></div>`;
}

function breakdown(stats,communes,esc){
    const towns=new URLSearchParams(location.search).get("sources")==="mairies";
    const data=towns?stats?.municipal:stats?.exploration;
    if(!data)return '<p class="ex-alert">Bilan par commune indisponible. Sources incomplètes.</p>';
    const kinds=["spot","service"];
    const metrics=[["new","Enrichis"],["confirmed","Avec confirmation"],["conflict","Avec contradiction"],["review","À vérifier"]];
    const lines=[(towns?"Discovery · Mairies · ":"Discovery · Toutes sources · ")+date(stats.date)+(stats.zone?"":" · Relevé partiel")];
    const tables=Object.entries(data).map(([slug,byKind])=>{
        const city=communes[slug];
        for(const kind of kinds){
            const n=byKind[kind],d=n.dossiers;
            lines.push(city+" · "+(kind==="spot"?"Spots":"Services")+" · "+stats.communes[slug][kind]+" dossiers, "+
                d.new+" enrichis, "+d.confirmed+" avec confirmation, "+d.conflict+" avec contradiction, "+d.review+" à vérifier. "+
                "Champs confirmés "+n.confirmed+", contradictions "+n.conflict+".");
        }
        return `<table class="ex-breakdown"><thead><tr><th scope="col">${esc(city)}</th><th scope="col">Spots</th><th scope="col">Services</th></tr></thead>
            <tbody><tr><th scope="row">Dossiers recensés</th>${kinds.map(k=>`<td>${stats.communes[slug][k]}</td>`).join("")}</tr>
            ${metrics.map(([key,label])=>`<tr><th scope="row">${label}</th>${kinds.map(k=>`<td>${byKind[k].dossiers[key]}</td>`).join("")}</tr>`).join("")}
            </tbody></table>`;
    }).join("");
    return `<div class="ex-line"><h2>Dossiers par commune</h2><button id="ex-copy-stats">Copier le bilan</button></div>
        <p id="ex-scope">${towns?'Mairies uniquement · <a href="?section=exploration#dossiers">Toutes les sources</a>':'Toutes les sources · <a href="?section=exploration&sources=mairies#dossiers">Mairies uniquement</a>'}</p>
        <p><a download href="/api/vsf/revue?section=status.txt">Télécharger le bilan complet (.txt)</a></p>
        <p>Lecture VSF du ${date(stats.date)} · Paris${stats.zone?"":" · relevé partiel"}</p>
        <p>Un dossier est enrichi si ${towns?"la mairie apporte une proposition d’ajout absente du calcul sans les mairies":"Exploration apporte au moins une nouvelle proposition d’ajout"}. Chaque ligne compte les dossiers distincts. Un dossier peut figurer sur plusieurs lignes.</p>
        ${tables}<p id="ex-stats-note" role="status"></p><pre hidden id="ex-stats-text">${esc(lines.join("\n"))}</pre>
        <small>Les propositions restent dans Discovery. Les données VSF sont en lecture seule.</small>`;
}

function assessment(q,esc){
    if(!q)return "";
    const names={reference:"Référence",geography:"Commune",topic:"Thème",identity:"Identité",recent:"Actualité"};
    return `<details class="ex-score"><summary>${q.score}/100 · ${count(q.read,"page")} · Qualification</summary>
        <p>${Object.entries(q.parts).map(([k,v])=>names[k]+" +"+v).join(" · ")}</p>
        ${q.allowed.map(a=>`<p>Page autorisée · ${esc(a.url)}</p>`).join("")}</details>`;
}

function renderDirectory(data,sites,communes,esc,selectHost){
    const box=el("annuaire");
    if(!data){box.hidden=true;return;}
    const rows=data.records;
    const tally=k=>rows.filter(r=>r.state===k).length;
    const sum=values=>Object.values(values).reduce((a,b)=>a+b,0);
    const labels={active:"Autorisés",pending:"À qualifier",excluded:"Écartés"};
    const badges={active:"Autorisé",pending:"À qualifier",excluded:"Écarté"};
    const origins=[...new Set(rows.flatMap(r=>r.origins))].sort();
    const named=h=>h.replace(/^www\./,"");
    const normalize=s=>s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g,"");
    const params=new URLSearchParams(location.search);
    const open=params.has("annuaire")||location.hash==="#annuaire";
    box.innerHTML=`<div class="ex-line"><h2>Annuaire des sources</h2><b>${rows.length} domaines</b></div>
        <div class="ex-tally">${Object.entries(labels).map(([k,label])=>
            `<button data-state="${k}"><b>${tally(k)}</b>${label}</button>`).join("")}</div>
        <p>Qualification sur l’accueil et les liens thématiques du site. Dès 75/100, seules les pages pertinentes et accessibles peuvent entrer dans la prochaine collecte. Sous 40, il faut assez de contenu pour écarter un domaine.</p>
        <details id="ex-index" ${open?"open":""}><summary>Consulter les domaines</summary>
            <div class="ex-find">
                <input type="search" id="ex-find" placeholder="Nom ou domaine" aria-label="Rechercher une source">
                <select id="ex-origin" aria-label="Origine des domaines"><option value="">Toutes les origines</option>
                ${origins.map(o=>`<option value="${esc(o)}">${esc(o)} (${rows.filter(r=>r.origins.includes(o)).length})</option>`).join("")}</select>
            </div>
            <div class="ex-line"><b id="ex-size" role="status"></b><button id="ex-clear">Tout afficher</button></div>
            <div id="ex-domains"></div>
        </details>
        <details><summary>DATAtourisme · ${sum(data.places)} fiches locales</summary>
            <p>Export Bretagne du ${data.date.split("-").reverse().join("/")} · ${sum(data.linked)} fiches avec site Web. Sélection GPS dans les trois communes.</p>
            ${Object.entries(communes).map(([slug,name])=>`<p>${esc(name)} · ${data.linked[slug]||0} sur ${data.places[slug]||0} avec un site</p>`).join("")}
            <p><a href="https://www.data.gouv.fr/datasets/datatourisme-la-plateforme-nationale-des-donnees-touristiques" rel="noopener noreferrer" target="_blank">ADN Tourisme · DATAtourisme (Licence Ouverte) ↗</a></p>
        </details>`;
    const assessed=rows.filter(r=>r.qualification);
    if(assessed.length){
        const totals=Object.keys(labels).map(k=>assessed.filter(r=>r.state===k).length);
        el("ex-index").insertAdjacentHTML("beforebegin",`<p>${assessed.length} domaines évalués · ${totals[0]} autorisés · ${totals[1]} en attente · ${totals[2]} écarté(s)</p>`);
        el("ex-size").parentNode.insertAdjacentHTML("beforebegin",'<label><input id="ex-tested" type="checkbox"> Domaines évalués uniquement</label>');
        el("ex-tested").onchange=()=>update();
    }
    let state="";
    function update(){
        const q=normalize(el("ex-find").value.trim()),origin=el("ex-origin").value;
        const filtered=rows.filter(r=>(!el("ex-tested")?.checked||r.qualification)&&(!state||state===r.state)&&(!origin||r.origins.includes(origin))&&
            normalize(r.host+" "+r.label+" "+r.towns.map(k=>communes[k]).join(" ")).includes(q));
        box.querySelectorAll("[data-state]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.state===state));
        el("ex-size").textContent=count(filtered.length,"domaine");
        el("ex-domains").innerHTML=filtered.map(r=>{
            const n=r.impact?.pages??sites[r.host]?.retained??0;
            return `<div class="ex-domain"><div class="ex-line"><b>${esc(r.host)}</b>
                <span class="ex-${r.state}">${badges[r.state]}</span></div>
                ${r.label==="Mairie"?"":`<p>${esc(r.label)}</p>`}
                <small>${r.origins.map(esc).join(" · ")}${r.towns.length?" ("+r.towns.map(k=>esc(communes[k])).join(", ")+")":""}</small>
                ${r.via?.length?`<p>Référencé par ${r.via.map(h=>esc(named(h))).join(", ")}</p>`:""}
                ${assessment(r.qualification,esc)}
                ${n&&r.impact?`<small>${count(n,"page")} · ${r.impact.storage?size(r.impact.storage)+" d’originaux":"Sans original complet"}</small>${impact(r.impact)}`:""}
                ${n?`<button data-host="${esc(r.host)}">Voir les pistes de ${esc(named(r.host))} (${n}) →</button>`:""}</div>`;
        }).join("")||"<p>Aucune source pour ces critères.</p>";
    }
    el("ex-find").oninput=update;
    el("ex-origin").onchange=update;
    box.onclick=e=>{
        const b=e.target.closest("button");if(!b)return;
        if(b.dataset.host)return selectHost(b.dataset.host);
        if(b.id==="ex-clear"){state="";if(el("ex-tested"))el("ex-tested").checked=false;el("ex-find").value=el("ex-origin").value="";}
        if(b.dataset.state){
            state=state===b.dataset.state?"":b.dataset.state;
            el("ex-index").open=true;
        }
        update();
    };
    update();
    el("ex-jump").onclick=()=>{el("ex-index").open=true;};
    if(open)requestAnimationFrame(()=>box.scrollIntoView());
}

export async function mount({esc,link}){
    const main=document.querySelector("main");
    main.id="exploration";
    document.title="Exploration · VanSpot Finder";
    document.querySelector("h1").textContent="Exploration";
    el("summary").textContent="Côtes-d’Armor";
    el("stamp").textContent="Lecture seule";
    main.innerHTML='<a href="?">‹ Découvertes</a><p role="status">Lecture du bilan…</p>';
    const r=await fetch("/api/vsf/revue?section=exploration",{cache:"no-store"});
    if(!r.ok)throw Error();
    const {exploration:x,impact:overall,stats,pages,date:stamp,communes,snapshot,zone}=await r.json();
    if(!x)throw Error();
    const limits=x.limits,sites=Object.entries(x.sites),total=key=>sites.reduce((sum,[,s])=>sum+s[key],0);
    const current=pages.filter(p=>p.checked===stamp);
    const partial=sites.some(([,s])=>s.stop||s.errors||s.dropped)||!current.length;
    const session=x.session;
    const manual=session?.minutes>0;
    const towns=session?.mode==="mairies";
    const endedEarly=manual&&!towns&&session.reason!=="Durée atteinte";
    el("stamp").textContent="VSF · "+date(snapshot);
    const slug=new URLSearchParams(location.search).get("commune");
    let city=Object.hasOwn(communes,slug)?slug:"",source="",cycle=null;
    main.innerHTML=`<div class="ex-line ex-nav"><a href="?">‹ Découvertes</a><a href="?section=depart">Départ de zéro</a><a id="ex-jump" href="#annuaire">Annuaire</a>${x.retention?'<a href="#stockage">Stockage</a>':""}${x.municipal?'<a href="#mairies">Mairies</a>':""}<a href="?section=couverture">Couverture</a>
        <button id="ex-refresh">Actualiser ↻</button></div>
        <section class="ex-head">
        <div class="ex-line"><strong>${towns?"Mairies · Passage terminé":endedEarly?"Collecte interrompue":partial?"Collecte partielle":"Collecte terminée"}</strong>
            <span>${date(stamp)} · Paris</span></div>
        <div class="ex-numbers">${[[x.retained,x.retained===1?"page retenue":"pages retenues"],[x.new,x.new===1?"nouvelle URL":"nouvelles URL"],[spots(current),spots(current)===1?"spot avec piste":"spots avec piste"]]
            .map(([n,label])=>`<div><b>${n}</b>${label}</div>`).join("")}</div>
        ${manual?`<p>Session manuelle · ${elapsed(session.seconds)} sur ${fmt(session.minutes)} min · ${count(session.passes,"passage")}</p>
        <p>${count(session.requests,"requête")} · ${size(session.traffic)} téléchargés · ${esc(session.reason)}</p>`:""}
        <p>${total("visited")} réponses analysées · ${sites.length} sites autorisés · ${towns?"Liens externes ignorés":x.external+" domaines externes non suivis"}</p>
        ${current.filter(p=>p.new).slice(0,2).map(p=>`<p class="ex-new">Nouvelle piste · ${esc(communes[p.slug])} · ${link(p.url,p.title)}</p>`).join("")}
        </section>
        ${!zone?'<p class="ex-alert">Rapprochement partiel, relevé de zone en attente.</p>':""}
        ${x.warning?'<p class="ex-alert" role="alert">Alerte de stockage · seuil de '+limits.warning+' % atteint</p>':""}
        ${sites.filter(([,s])=>!towns&&(s.stop||s.errors||s.dropped)).map(([domain,s])=>
            `<p class="ex-alert">${esc(domain)} · ${esc(s.stop)||"Bilan incomplet"} · ${s.errors} erreur(s) · ${s.dropped} hors file</p>`).join("")}
        <div class="ex-grid"><div>
        ${retained(x)}
        ${municipal(x.municipal,esc)}
        <section><h2>Par commune</h2><div id="ex-towns"></div>
        <p>Les rapprochements par nom ou distance sont à vérifier. Ils ne modifient ni les scores ni les fiches VSF.</p></section>
        <section id="dossiers">${breakdown(stats,communes,esc)}</section>
        <section id="apports"><h2>Apports aux dossiers</h2>
        ${impact(overall)}
        <p>${pages.filter(p=>p.observations).length} pages avec des informations extraites sur ${pages.length}. Un champ est compté une seule fois par dossier. Les fiches VSF restent en lecture seule.</p>
        <p>Les données incomplètes ou ambiguës restent à vérifier. Les résultats par domaine peuvent se recouper.</p></section>
        <section id="annuaire"></section>
        <section><h2>Consommation du pilote</h2><p>Cumul du ${x.day.split("-").reverse().join("/")} · heure de Paris</p>
        ${x.qualification?`<p>Qualification du ${date(x.qualification.date)} · ${count(x.qualification.requests,"requête")} · ${size(x.qualification.traffic)}</p>`:""}
        <p>${count(x.requests,"requête")} · ${size(x.traffic)} téléchargés sur l’ensemble des sources</p>
        ${x.retention?"":gauge("Stockage",x.storage,limits.storage,size)}
        <p>Sur le mois · ${size(x.month)} téléchargés</p>
        <p>Archives du collecteur hors VPS · HTML ${size(x.archives.html)} · PDF ${size(x.archives.pdf)}. Le stockage inclut le journal.</p>
        <p>Seul le stockage est plafonné. Alerte à ${limits.warning} %, arrêt avant dépassement.</p>
        <p>${fmt(x.pending)} URL en attente. Chaque mairie est parcourue sur son propre domaine, dans le respect de ses règles d’accès.</p></section>
        <section><h2>Collecte manuelle</h2>
        <p>Aucune relance quotidienne. Pour le prochain passage, copiez la demande dans la conversation Discovery de ChatGPT. Le bilan s’affichera ici après publication.</p>
        <form id="ex-request">
            <label>Parcours <select id="ex-mode"><option value="mairies" ${towns?"selected":""}>Mairies · Reprendre</option><option value="sites" ${towns?"":"selected"}>Sources ciblées</option></select></label>
            <label>Durée maximale en minutes <input id="ex-duration" type="number" inputmode="numeric" min="1" step="1" required value="${towns?10:60}"></label>
            <button type="submit">Copier la demande</button>
        </form>
        <p id="ex-copy" role="status"></p></section>
        <section><h2>Sources du dernier parcours</h2>
        ${sites.map(([domain,s])=>`<details><summary>${esc(domain.replace(/^www\./,""))} · ${s.retained} URL</summary>
            <p>${s.requests} requêtes sur la journée · ${s.visited} réponses analysées · ${s.ignored} URL écartées · ${s.duplicates} doublons évités</p>
            <p>${count(spots(current.filter(p=>host(p)===domain)),"spot")} avec piste${towns?"":" · profondeur "+s.depth}</p></details>`).join("")}
        <p>${total("ignored")} URL écartées · ${total("duplicates")} doublons évités · ${count(x.changed,"fichier")} dont le contenu brut a changé</p></section>
        </div><section id="ex-pages"></section></div>`;
    if(el("ex-copy-stats"))el("ex-copy-stats").onclick=async()=>{
        const report=el("ex-stats-text");
        try{
            await navigator.clipboard.writeText(report.textContent);
            el("ex-stats-note").textContent="Bilan copié.";
        }catch{
            report.hidden=false;
            el("ex-stats-note").textContent="Sélectionnez le bilan ci-dessous pour le copier.";
        }
    };
    if(location.hash==="#stockage"&&el("stockage"))requestAnimationFrame(()=>el("stockage").scrollIntoView());
    if(location.hash==="#mairies"&&el("mairies"))requestAnimationFrame(()=>el("mairies").scrollIntoView());
    if(location.hash==="#dossiers")requestAnimationFrame(()=>el("dossiers").scrollIntoView());
    el("ex-refresh").onclick=()=>location.reload();
    el("ex-request").onsubmit=async event=>{
        event.preventDefault();
        const minutes=el("ex-duration").valueAsNumber;
        const request=el("ex-mode").value==="mairies"
            ?`Reprends maintenant la collecte municipale de Pléhédel, Lanloup et Paimpol pendant ${minutes} minutes maximum avec le seul plafond de stockage, sans planification. Vérifie et publie le bilan sur Discovery.`
            :`Lance maintenant une collecte manuelle Discovery de ${minutes} minutes sur Pléhédel, Lanloup et Paimpol avec le seul plafond de stockage, sans planification. Vérifie et publie le bilan sur Discovery.`;
        const status=el("ex-copy");
        try{
            await navigator.clipboard.writeText(request);
            status.textContent="Demande copiée. Collez-la dans ChatGPT pour lancer la collecte.";
        }catch{status.textContent=request;}
    };
    el("ex-mode").onchange=el("ex-duration").oninput=()=>{el("ex-copy").textContent="";};
    function draw(){
        const tabs={"":"Toutes",...communes};
        el("ex-towns").innerHTML=Object.entries(tabs).map(([id,name])=>{
            const rows=pages.filter(p=>!id||p.slug===id);
            return `<button data-city="${esc(id)}" aria-pressed="${city===id}"><b>${esc(name)}</b>
                <span>${rows.length} URL · ${count(spots(rows),"spot")} <span aria-hidden="true">›</span></span></button>`;
        }).join("");
        const rows=pages.filter(p=>(!city||p.slug===city)&&(!source||host(p)===source)&&(!cycle||p.municipalCycle===cycle))
            .sort((a,b)=>Number(!!b.readings?.length)-Number(!!a.readings?.length)||Number(!!a.temporary)-Number(!!b.temporary)||Number(!!b.new)-Number(!!a.new)||b.spots.length-a.spots.length);
        el("ex-pages").innerHTML=`<div class="ex-line"><h2>Pistes · ${esc(tabs[city])}</h2>
            <a href="#ex-towns">Communes ↑</a></div>
            ${source?`<div class="ex-line ex-selected"><b>${esc(source)}</b><button id="ex-all">Retirer le filtre ×</button></div>`:""}
            <a href="?section=couverture&internet=1&commune=${city}">Voir dans Couverture →</a>
            ${rows.map(p=>`<div class="ex-page"><small>${esc(communes[p.slug])} · ${esc(host(p).replace(/^www\./,""))}
                ${p.new?" · Nouvelle URL":""}${p.kind==="pdf"?" · PDF":""}${p.known?" · Déjà connue":""}</small>
                <div>${link(p.url,p.title)}</div>
                ${p.temporary?"<small>Mesure temporaire · Vérifier les dates d’application</small>":""}
                ${p.topics?.length?`<p class="ex-topics">${p.topics.map(esc).join(" · ")}</p>`:""}
                ${p.readings?.length?`<details class="ex-readings"><summary>Observations municipales (${p.readings.length})</summary>
                    ${p.readings.map(f=>`<p><b>${esc(f.place)}</b> · ${esc(f.label)} · ${esc(f.value)}${f.year?" · "+esc(f.year):""}
                    ${f.page?link(p.url+"#page="+Number(f.page),"Page "+Number(f.page)):""}<br>${esc(f.excerpt)}
                    ${f.issue?"<br><em>"+esc(f.issue)+"</em>":""}</p>`).join("")}</details>`:""}
                ${p.refs?.length?`<details class="ex-refs"><summary>Pages à vérifier${p.ocr?" · Texte reconnu sur scan":""}</summary>
                    ${p.refs.map(ref=>`<p>${link(p.url+"#page="+Number(ref.page),"Page "+Number(ref.page))} · ${ref.topics.map(esc).join(" · ")}</p>`).join("")}</details>`:""}
                ${p.checked!==stamp?`<p>Ancienne piste · ${date(p.checked)}</p>`:""}
                <small>${p.observations?count(p.observations,"observation"):"Aucun fait extrait"} · ${p.retention==="excerpt"?"Extrait seul":p.retention==="facts"?"Preuve et faits":p.retention==="retry"?"À relire":size(p.packed||0)+" archivés"}</small>
                ${(p.targets||[]).map(t=>`<a class="ex-target" href="?section=couverture&commune=${p.slug}&fiche=${t.kind}-${Number(t.id)}">
                    ${t.kind==="spot"?"Spot":"Service"} · ${esc(t.name)} #${Number(t.id)} · Voir les apports →</a>`).join("")}
                ${p.spots.filter(s=>!p.targets?.some(t=>t.kind==="spot"&&s.id===t.id)).map(s=>`<a class="ex-match" href="?section=couverture&commune=${p.slug}&fiche=spot-${Number(s.id)}">
                    ${esc(s.name)} #${Number(s.id)} · ${esc(s.reason)} →</a>`).join("")}</div>`).join("")||"<p>Aucune piste.</p>"}`;
    }
    function filterHost(h,municipalCycle=null){
        cycle=municipalCycle;
        source=h;
        city="";
        history.replaceState(null,"","?section=exploration#ex-pages");
        draw();
        el("ex-pages").scrollIntoView();
    }
    renderDirectory(x.directory,x.sites,communes,esc,filterHost);
    if(el("mairies"))el("mairies").onclick=e=>{
        const b=e.target.closest("[data-town-host]");
        if(b)filterHost(b.dataset.townHost,x.municipal.sites[b.dataset.townHost].cycle);
    };
    el("ex-pages").onclick=e=>{
        if(e.target.id==="ex-all"){source="";cycle=null;draw();}
    };
    el("ex-towns").onclick=e=>{
        const target=e.target.closest("button");
        if(!target)return;
        source="";cycle=null;city=target.dataset.city;
        history.replaceState(null,"","?section=exploration"+(city?"&commune="+city:""));
        draw();
        if(matchMedia("(max-width:760px)").matches)el("ex-pages").scrollIntoView();
        else el("ex-towns").querySelector('[aria-pressed="true"]').focus();
    };
    draw();
}
