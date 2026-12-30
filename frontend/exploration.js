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
    const {exploration:x,pages,date:stamp,communes,snapshot,zone}=await r.json();
    if(!x)throw Error();
    const limits=x.limits,sites=Object.entries(x.sites),total=key=>sites.reduce((sum,[,s])=>sum+s[key],0);
    const current=pages.filter(p=>p.checked===stamp);
    const partial=sites.some(([,s])=>s.stop||s.errors||s.dropped)||!current.length;
    const session=x.session;
    const manual=session?.minutes>0;
    const endedEarly=manual&&session.reason!=="Durée atteinte";
    el("stamp").textContent="VSF · "+date(snapshot);
    const slug=new URLSearchParams(location.search).get("commune");
    let city=Object.hasOwn(communes,slug)?slug:"";
    main.innerHTML=`<div class="ex-line ex-nav"><a href="?">‹ Découvertes</a><a href="?section=couverture">Couverture</a>
        <button id="ex-refresh">Actualiser ↻</button></div>
        <section class="ex-head">
        <div class="ex-line"><strong>${endedEarly?"Collecte interrompue":partial?"Collecte partielle":"Collecte terminée"}</strong>
            <span>${date(stamp)} · Paris</span></div>
        <div class="ex-numbers">${[[x.retained,x.retained===1?"page retenue":"pages retenues"],[x.new,x.new===1?"nouvelle URL":"nouvelles URL"],[spots(current),spots(current)===1?"spot avec piste":"spots avec piste"]]
            .map(([n,label])=>`<div><b>${n}</b>${label}</div>`).join("")}</div>
        ${manual?`<p>Session manuelle · ${elapsed(session.seconds)} sur ${fmt(session.minutes)} min · ${count(session.passes,"passage")}</p>
        <p>${count(session.requests,"requête")} · ${size(session.traffic)} téléchargés · ${esc(session.reason)}</p>`:""}
        <p>${total("visited")} réponses analysées · ${sites.length} sites autorisés · ${x.external} domaines externes non suivis</p>
        ${current.filter(p=>p.new).slice(0,2).map(p=>`<p class="ex-new">Nouvelle piste · ${esc(communes[p.slug])} · ${link(p.url,p.title)}</p>`).join("")}
        </section>
        ${!zone?'<p class="ex-alert">Rapprochement partiel, relevé de zone en attente.</p>':""}
        ${x.warning?'<p class="ex-alert" role="alert">Alerte de stockage · seuil de '+limits.warning+' % atteint</p>':""}
        ${sites.filter(([,s])=>s.stop||s.errors||s.dropped).map(([domain,s])=>
            `<p class="ex-alert">${esc(domain)} · ${esc(s.stop)||"Bilan incomplet"} · ${s.errors} erreur(s) · ${s.dropped} hors file</p>`).join("")}
        <div class="ex-grid"><div>
        <section><h2>Par commune</h2><div id="ex-towns"></div>
        <p>Les rapprochements par nom ou distance sont à vérifier. Ils ne modifient ni les scores ni les fiches VSF.</p></section>
        <section><h2>Budget du pilote</h2><p>Cumul du ${date(stamp).split(" ")[0]} · heure de Paris</p>
        ${gauge("Requêtes",x.requests,limits.requests)}
        ${gauge("Téléchargements",x.traffic,limits.traffic,size)}
        ${gauge("Stockage",x.storage,limits.storage,size)}
        <p>Sur le mois · ${size(x.month)} téléchargés</p>
        <p>Archives du collecteur hors VPS · HTML ${size(x.archives.html)} · PDF ${size(x.archives.pdf)}. Le stockage inclut le journal.</p>
        <details><summary>Limites du collecteur</summary>
        <p>${limits.host} requêtes par site et par jour, robots et redirections compris. Profondeur maximale de ${limits.depth} niveaux. HTML limité à ${size(limits.html)}, PDF à ${size(limits.pdf)}.</p>
        <p>${fmt(x.pending)} en attente sur ${fmt(limits.queue)} places. Alerte à ${limits.warning} % du stockage, arrêt avant dépassement.</p>
        </details></section>
        <section><h2>Collecte manuelle</h2>
        <p>Aucune relance quotidienne. Pour le prochain passage, copiez la demande dans la conversation Discovery de ChatGPT. Le bilan s’affichera ici après publication.</p>
        <form id="ex-request">
            <label>Durée en minutes <input id="ex-duration" type="number" inputmode="numeric" min="1" max="1440" step="1" required value="60"></label>
            <button type="submit">Copier la demande</button>
        </form>
        <p id="ex-copy" role="status"></p></section>
        <section><h2>Sources autorisées</h2>
        ${sites.map(([domain,s])=>`<details><summary>${esc(domain.replace(/^www\./,""))} · ${s.retained} URL</summary>
            <p>${s.requests}/${limits.host} requêtes · ${s.visited} réponses analysées · ${s.ignored} URL écartées · ${s.duplicates} doublons évités</p>
            <p>${count(spots(current.filter(p=>host(p)===domain)),"spot")} avec piste · profondeur ${s.depth}/${limits.depth}</p></details>`).join("")}
        <p>${total("ignored")} URL écartées · ${total("duplicates")} doublons évités · ${count(x.changed,"fichier")} dont le contenu brut a changé</p></section>
        </div><section id="ex-pages"></section></div>`;
    el("ex-refresh").onclick=()=>location.reload();
    el("ex-request").onsubmit=async event=>{
        event.preventDefault();
        const minutes=el("ex-duration").valueAsNumber;
        const request=`Lance maintenant une collecte manuelle Discovery de ${minutes} minutes sur Pléhédel, Lanloup et Paimpol avec les plafonds existants, sans planification. Vérifie et publie le bilan sur Discovery.`;
        const status=el("ex-copy");
        try{
            await navigator.clipboard.writeText(request);
            status.textContent="Demande copiée. Collez-la dans ChatGPT pour lancer la collecte.";
        }catch{status.textContent=request;}
    };
    el("ex-duration").oninput=()=>{el("ex-copy").textContent="";};
    function draw(){
        const tabs={"":"Toutes",...communes};
        el("ex-towns").innerHTML=Object.entries(tabs).map(([id,name])=>{
            const rows=current.filter(p=>!id||p.slug===id);
            return `<button data-city="${esc(id)}" aria-pressed="${city===id}"><b>${esc(name)}</b>
                <span>${rows.length} URL · ${count(spots(rows),"spot")} <span aria-hidden="true">›</span></span></button>`;
        }).join("");
        const rows=pages.filter(p=>!city||p.slug===city).sort((a,b)=>Number(!!b.new)-Number(!!a.new)||b.spots.length-a.spots.length);
        el("ex-pages").innerHTML=`<div class="ex-line"><h2>Pistes · ${esc(tabs[city])}</h2>
            <a href="#ex-towns">Communes ↑</a></div>
            <a href="?section=couverture&internet=1&commune=${city}">Voir dans Couverture →</a>
            ${rows.map(p=>`<div class="ex-page"><small>${esc(communes[p.slug])} · ${esc(host(p).replace(/^www\./,""))}
                ${p.new?" · Nouvelle URL":""}${p.kind==="pdf"?" · PDF":""}${p.known?" · Déjà connue":""}</small>
                <div>${link(p.url,p.title)}</div>
                ${p.checked!==stamp?`<p>Ancienne piste · ${date(p.checked)}</p>`:""}
                ${p.spots.map(s=>`<a class="ex-match" href="?section=couverture&commune=${p.slug}&fiche=spot-${Number(s.id)}">
                    ${esc(s.name)} #${Number(s.id)} · ${esc(s.reason)} →</a>`).join("")}</div>`).join("")||"<p>Aucune piste.</p>"}`;
    }
    el("ex-towns").onclick=e=>{
        const target=e.target.closest("button");
        if(!target)return;
        city=target.dataset.city;
        history.replaceState(null,"","?section=exploration"+(city?"&commune="+city:""));
        draw();
        if(matchMedia("(max-width:760px)").matches)el("ex-pages").scrollIntoView();
        else el("ex-towns").querySelector('[aria-pressed="true"]').focus();
    };
    draw();
}
