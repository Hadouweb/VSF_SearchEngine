// Le moteur fournit les décisions. L'interface ne recalcule aucun score.
const titles={charge:"Tarif",pricing:"Tarification"};
const actions={ajouter:"Ajouter",modifier:"Modifier",conserver:"Conserver",arbitrer:"À arbitrer"};
const criteria={autorite:"Autorité",lieu:"Lieu",actualite:"Actualité",precision:"Précision",confirmation:"Confirmation"};
const esc=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const value=x=>esc(({free:"Gratuit",paid:"Payant",included:"Inclus",unknown:"Inconnu"})[x]??x??"Non renseigné");
const date=x=>new Date(x).toLocaleDateString("fr-FR");
export function priceTarget(item){
    if(item.action==="remove")return;
    return item.g.tarifs?.find(t=>t.nature===item.kind&&t.id===(item.point?.id??null)
        &&(item.kind==="spot"||t.fonction===item.serviceType));
}
export function matchesPrice(item,filter){
    if(!filter)return true;
    const target=priceTarget(item);
    return !!target&&Object.values(target.decisions).some(d=>filter==="all"?d.valeurs.length:
        filter==="change"?["ajouter","modifier"].includes(d.action):d.action===filter);
}
export function priceButton(target,key){
    const d=target?.decisions[key];
    if(!d?.valeurs.length)return "";
    const scores=d.valeurs.map(c=>c.score+"/100").join(" · ");
    const change=["ajouter","modifier"].includes(d.action);
    return `<button type="button" class="price-choice ${d.action}" data-price="${key}" aria-haspopup="dialog">
        <span>Moteur · ${actions[d.action]}</span><b>${scores} ›</b>
        ${change?`<strong>${value(d.proposition)}</strong>`:""}</button>`;
}
export function sourceScores(target,key,refs,showValue){
    const d=target?.decisions[key];
    if(!d)return "";
    return d.valeurs.map(c=>{
        const scores=c.preuves.filter(p=>refs.includes(p.source.ref)).map(p=>p.score);
        if(!scores.length)return "";
        return `<button class="price-source" data-price="${key}" aria-haspopup="dialog">
            ${showValue?value(c.valeur)+" · ":""}Confiance ${Math.max(...scores)}/100 ›</button>`;
    }).join("");
}
function renderProof(proof,target,link){
    const s=proof.source,osm=s.type==="osm",same=osm&&target.origine==="osm"&&s.ref===target.objet;
    const original=same?" · Origine de la fiche VSF":"";
    const stamp=osm?"Version "+esc(s.version)+" du "+date(s.revision):"Collecté le "+date(s.collecte);
    return `<div class="price-proof"><b>${link(s.url,osm?"OpenStreetMap · "+s.ref:s.ref+" · "+s.origine)}</b>
        <small>Source · ${proof.score}/100 · ${stamp}${original} · ${s.validite?"Tarif "+esc(s.validite):"Validité non datée"}</small>
        <blockquote>${esc(s.extrait)}</blockquote>
        ${proof.reserve?`<p class="price-note">${esc(proof.reserve)}</p>`:""}
        ${!osm&&/^D\d+$/.test(s.ref)?`<button data-page="${s.ref.slice(1)}">Lire le document complet →</button>`:""}</div>`;
}
function decisionDetail(target,key,link){
    const d=target.decisions[key];
    if(!d?.valeurs.length)return "";
    const change=["ajouter","modifier"].includes(d.action);
    return `<section class="price-detail">
        <div class="price-head"><b>${titles[key]}</b><span>${actions[d.action]}</span></div>
        <p>VSF · ${target.id?value(d.actuel):"Fiche à créer ou à identifier"}${change?" → <b>"+value(d.proposition)+"</b>":""}</p>
        <p>${esc(d.motif)}${d.action==="arbitrer"?" · Aucun changement proposé.":""}</p>
        ${d.valeurs.map(c=>`<article class="price-candidate">
            <div class="price-head"><strong>${value(c.valeur)}</strong><b>${c.score}/100</b></div>
            <div class="price-parts">${Object.entries(c.detail).map(([k,n])=>`<span>${criteria[k]} <b>+${n}</b></span>`).join("")}</div>
            ${c.preuves.map(proof=>renderProof(proof,target,link)).join("")}
        </article>`).join("")}
    </section>`;
}
export function priceDetails(targets,key,types,link,meta){
    return `<div class="price-details">${targets.map(t=>{
        const name=t.nature==="spot"?"Spot":types[t.fonction]||"Prestation à identifier";
        return `<h3>${esc(name)} ${t.id?"#"+t.id:"· "+esc(t.statut)}</h3>
            ${(key?[key]:["charge","pricing"]).map(k=>decisionDetail(t,k,link)).join("")}`;
    }).join("")}
    <details><summary>Comment lire le score ?</summary>
    <p>Le score mesure les preuves d’une valeur. Le moteur retient la meilleure source selon son autorité (35), le lieu (20), l’actualité du tarif (15) et la précision (15).</p>
    <p>Deux origines concordantes ajoutent 8 points, trois en ajoutent 12 et quatre ou plus en ajoutent 15. Une fiche issue d’OSM ne compte pas comme confirmation indépendante d’OSM.</p>
    <p>Une date de collecte ne suffit pas à dater le tarif. Une contradiction, une unité incertaine ou un doute sur le lieu peuvent imposer un arbitrage même avec un score élevé.</p>
    <small>Calcul du ${date(meta.date_tarifs)} · Extrait OSM du ${date(meta.date_osm)}</small></details></div>`;
}
