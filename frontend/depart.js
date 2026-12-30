const el=id=>document.getElementById(id);
const fmt=(n,d=0)=>n.toLocaleString("fr-FR",{maximumFractionDigits:d});
const date=value=>new Date(value).toLocaleString("fr-FR",{timeZone:"Europe/Paris",day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"});
const host=url=>new URL(url).hostname.replace(/^www\./,"");
const states={known:"Retrouvé",unmatched:"Sans correspondance",review:"À vérifier"};

export async function mount({esc,link}){
    const main=document.querySelector("main");
    main.id="depart";
    document.title="Départ de zéro · Discovery";
    document.querySelector("h1").textContent="Départ de zéro";
    el("summary").textContent="Exploration autonome";
    main.innerHTML='<a href="?section=exploration">‹ Exploration</a><p role="status">Lecture du bilan…</p>';
    const r=await fetch("/api/vsf/revue?section=depart",{cache:"no-store"});
    if(!r.ok)throw Error();
    const {total:t,sites,records,towns,stats,zone,seconds,started,date:end,snapshot}=await r.json();
    el("stamp").textContent="VSF en lecture seule";
    const badge=check=>`<span class="dz-badge ${check.state}">${states[check.state]}</span>`;
    const detail=check=>`<p>${esc(check.reason)}</p>`+check.matches.map(m=>
        `<a class="dz-link" href="?section=couverture&amp;commune=${encodeURIComponent(m.slug)}&amp;fiche=${m.kind}-${encodeURIComponent(m.id)}">${esc(m.name||"Fiche VSF")} #${esc(m.id)}${m.distance==null?"":" · "+fmt(m.distance)+" m"} →</a>`).join("");
    const metric=(n,label)=>`<div><b>${fmt(n)}</b>${label}</div>`;
    const table=(title,data)=>`<table><thead><tr><th scope="col">${esc(title)}</th><th scope="col">Spots</th><th scope="col">Services</th></tr></thead>
        <tbody>${Object.entries({...states,total:"Total web"}).map(([k,label])=>`<tr><th scope="row">${label}</th><td>${data.spot[k]}</td><td>${data.service[k]}</td></tr>`).join("")}</tbody></table>`;
    const options=(choices)=>Object.entries(choices).map(([k,v])=>`<option value="${esc(k)}">${esc(v)}</option>`).join("");
    const source=(s,i)=>`<div class="dz-source">${link(s.url,(i+1)+" · "+host(s.url))}
        <p>${esc(s.title)}${s.lat!=null?" · "+s.lat.toFixed(5)+", "+s.lon.toFixed(5):" · "+fmt(s.capacity)+" places"}</p>
        <small>${date(s.checked)} · SHA-256 ${esc(s.sha256.slice(0,12))}…</small></div>`;
    const service=(s,sources)=>`<div class="dz-service"><div class="dz-row"><b>${esc(s.name)}</b>${badge(s.comparison)}</div>
        ${detail(s.comparison)}<p>${s.proofs.map(p=>link(sources[p.source].url,"« "+p.label+" » · "+(p.source+1))).join(" · ")}</p></div>`;
    const card=p=>`<details class="dz-place">
        <summary><span>${esc(p.name)}</span><div class="dz-row"><small>${esc(towns[p.slug].name)} · ${p.lat!=null?p.services.length+" service"+(p.services.length>1?"s":""):"Sans GPS"}</small>${badge(p.comparison)}</div></summary>
        ${detail(p.comparison)}
        ${p.lat==null?`<p>${fmt(p.capacity)} places mentionnées. Hors total des spots géolocalisés.</p>`:
            `<p>GPS du lieu · ${p.lat.toFixed(6)}, ${p.lon.toFixed(6)}${p.spread?" · Écart maximal entre sources de "+fmt(p.spread)+" m":""}</p>`}
        ${p.spread>100?'<p class="dz-warning">Les sources situent le lieu à plus de 100 m d’écart. Vérifier le regroupement.</p>':""}
        ${p.services.map(s=>service(s,p.sources)).join("")}
        <details class="dz-sources"><summary>Sources web (${p.sources.length})</summary>${p.sources.map(source).join("")}</details></details>`;
    const townsList=Object.entries(towns);
    main.innerHTML=`<div class="dz-row dz-nav"><a href="?section=exploration">‹ Exploration</a><a href="?section=couverture">Couverture</a><a href="#lieux">Voir les lieux ↓</a></div>
        <section class="dz-head">
          <div class="dz-row"><b>${sites.length} URL de départ · ${fmt(seconds/60,1)} min</b><span>${date(started)} · Paris</span></div>
          <div class="dz-metrics">${metric(t.documents,"Documents")}${metric(t.spots,"Spots GPS")}${metric(t.services,"Services")}</div>
          <p>Le moteur a parcouru ${sites.length} domaines sans fiche de départ. Après dédoublonnage, il a comparé les résultats à VSF.</p>
          <p>${fmt(t.unlocated)} parkings cités sans coordonnées restent hors total.</p>
        </section>
        <section><div class="dz-row"><h2>Comparaison VSF</h2><a download href="/api/vsf/revue?section=depart.txt">Bilan .txt ↓</a></div>
          <p>Relevé du ${date(snapshot)} · Paris · <a href="?section=depart">Actualiser</a></p>
          ${zone?"":'<p class="dz-warning">Relevé partiel. Les absences non vérifiables restent à contrôler.</p>'}
          ${table("3 communes",stats)}
          <p>« Sans correspondance » signale un candidat à vérifier avant toute création. L’accès en van reste à confirmer.</p>
          <details id="dz-towns" open><summary>Détail par commune</summary><div class="dz-grid">${townsList.map(([slug,d])=>`<div>
          ${table(d.name,d)}${d.unlocated?`<p>+ ${d.unlocated} mentions sans GPS</p>`:""}
          <a class="dz-link" href="#lieux" data-city="${slug}">Voir les lieux →</a></div>`).join("")}</div></details>
          <details><summary>Comment lire ces résultats ?</summary>
          <p>Un spot retrouvé a un nom distinctif, une catégorie compatible et une seule correspondance à 150 m ou moins dans la commune. Un voisin à 500 m ou un homonyme suffit à déclencher une vérification en cas de doute.</p>
          <p>Un service représente une prestation signalée sur un site, une fois par catégorie. Son GPS précis et son accès public restent inconnus. La reconnaissance exige un rattachement VSF au même spot et une distance de 150 m au plus du lieu.</p>
          <p>La zone couvre l’eau, la vidange, l’électricité, les toilettes, les douches et les tables de pique-nique. Une poubelle absente de ce relevé reste à vérifier.</p></details>
        </section>
        <section><details class="dz-run"><summary>Collecte · ${fmt(t.discovered)} URL supplémentaires</summary>
          <p>Fin le ${date(end)} · ${fmt(t.requests)} requêtes, robots et redirections compris · pic de ${fmt(t.peak)} requêtes simultanées.</p>
          <p>${fmt(t.html)} HTML + ${fmt(t.pdf)} PDF, dont ${fmt(t.ocr)} lus par reconnaissance de caractères · ${fmt(t.maps)} plans · ${fmt(t.documents/seconds,2)} document/s.</p>
          <p>${fmt(t.pending)} URL encore en attente · ${fmt(t.errors)} erreurs ou refus · ${fmt(t.metadata)} documents réduits à leurs métadonnées.</p>
          <p>${fmt(t.traffic/1e6,1)} Mo reçus · ${fmt(t.retainedBytes/1e3,1)} ko de journal local final. Les fichiers de travail temporaires sont exclus.</p>
          <p>${t.evidencePages} pages citent des lieux. Sur ${t.mentions} mentions, ${t.duplicates} ont été regroupées. Sur ${t.serviceMentions} mentions de services, ${t.serviceDuplicates} sont répétées.</p>
          ${sites.map(s=>`<div class="dz-source">${link(s.seed)}
             <p>${fmt(s.documents)} documents · ${s.leads} mentions · ${fmt(s.pending)} en attente · ${s.errors} erreur(s)</p></div>`).join("")}</details>
        </section>
        <section id="lieux"><div class="dz-row"><h2>Lieux et services</h2><span id="dz-size" role="status"></span></div>
          <div class="dz-filter"><select id="dz-city" aria-label="Commune">${options({"":"3 communes",...Object.fromEntries(townsList.map(([k,d])=>[k,d.name]))})}</select>
          <select id="dz-state" aria-label="État du lieu ou de ses services">${options({"":"Tous les états",...states,text:"Sans GPS"})}</select></div>
          <p>Le filtre garde le lieu si lui ou un de ses services correspond.</p><div id="dz-list"></div></section>`;
    const city=el("dz-city"), state=el("dz-state");
    function refresh(){
        const selected=records.filter(p=>(!city.value||city.value===p.slug)&&
            (!state.value||(state.value==="text"?p.lat==null:[p,...p.services].some(r=>r.comparison.state===state.value))));
        el("dz-size").textContent=selected.length+" / "+records.length;
        el("dz-list").innerHTML=selected.map(card).join("")||"<p>Aucun lieu pour ces filtres.</p>";
    }
    city.onchange=state.onchange=refresh;
    main.querySelectorAll("[data-city]").forEach(a=>a.onclick=()=>{
        city.value=a.dataset.city; state.value=""; refresh();
    });
    const requested=new URLSearchParams(location.search).get("commune");
    if(Object.hasOwn(towns,requested))city.value=requested;
    refresh();
}
