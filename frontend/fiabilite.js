import {serviceView} from "./propositions.js";

export const levels={fiable:"Fiables",probable:"Probables",documenter:"À documenter",contradictoire:"Contradictoires",suppression:"Suppressions à étudier",
    dt:"DATAtourisme · correspondance",dt_piste:"DATAtourisme · piste",retenu:"Exploration · preuve retenue",piste:"Exploration · piste à vérifier",sans_preuve:"Exploration · sans preuve nouvelle"};
export function matchLevel(r,level){
    if(level==="dt"||level==="dt_piste")return r.datatourisme?.etat===(level==="dt"?"rapproche":"piste");
    return !level||r.niveau===level||r.exploration?.etat===level;
}
function exploration(r){
    const e=r.exploration;
    const d=r.datatourisme;
    const dt=d&&d.etat!=="absent"?'<p class="price-note"><b>DATAtourisme</b> · V2 '+d.avant+' → '+r.score+'/100'+(d.etat==="piste"?" · À vérifier":"")+'</p>':"";
    if(!e)return dt;
    const status=e.documents?levels[e.etat]:"Exploration · aucun texte exploitable";
    return `<p class="price-note"><b>${status}</b> · V2 ${e.avant} → ${d?.avant??r.score}/100 · ${e.documents} document${e.documents>1?"s":""} exploitable${e.documents>1?"s":""}</p>`+dt;
}
const labels={fiable:"Fiable",probable:"Probable",documenter:"À documenter",contradictoire:"Contradictoire",suppression:"Suppression à étudier"};
export const sorts={asc:"V2 croissant",desc:"V2 décroissant",historique:"Historique décroissant"};
const criteria={osm:["Qualité OSM",20],web:["Sources web",25],usage:["Usage",30],confirmation:["Confirmation",15],actualite:["Fraîcheur",10]};
const esc=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

export function addReliability(entries,groups){
    for(const g of groups)for(const r of g.fiabilite||[]){
        const item=entries.find(x=>x.g===g&&x.action==="edit"&&x.kind===r.kind&&x.point.id===r.id)
            ||serviceView(g,g.services.find(s=>s.id===r.id));
        entries.push({...item,action:"fiabilite",contextOnly:false,reliability:r});
    }
}
export function rankItems(items,sort){
    const val=x=>sort==="historique"?x.reliability.historique??-1:x.reliability.score;
    return items.sort((a,b)=>(sort==="asc"?1:-1)*(val(a)-val(b))||a.point.id-b.point.id);
}
export function scoreBadge(r){
    return `<span class="trust-tag ${r.niveau}">${labels[r.niveau]} · ${r.score}/100</span>`;
}
export function scoreCard(r,summary){
    const stats=summary[r.kind];
    const rank=k=>r["rang_"+k]?`Rang ${r["rang_"+k]} sur ${stats[k].n}`:
        r[k]==null?"Indisponible":"Même score sur les "+stats[k].n+" fiches";
    const sourceCount=r.origines+" origine"+(r.origines===1?" retenue":"s retenues");
    return `<section class="trust-card" aria-label="Comparaison des scores">
        <div class="trust-stats">
            <div><small>Fiabilité V2</small>${scoreBadge(r)}<small>${rank("score")}</small></div>
            <div><small>Historique brut</small><b>${r.historique??"—"}</b><small>${rank("historique")}</small></div>
            <div class="trust-explain"><b>${esc(r.motif)}</b>${r.alerte?`<small>${esc(r.alerte)}</small>`:""}
            <button data-panel="fiabilite" aria-haspopup="dialog">Calcul et preuves · ${sourceCount} →</button></div>
        </div>
        ${exploration(r)}
        <div class="trust-bars">${Object.entries(criteria).map(([k,[name,max]])=>
            `<div><div>${k==="usage"?(r.kind==="spot"?"Usage van":"Utilisabilité"):name} <b>${r.detail[k]}/${max}</b></div>
            <meter min="0" max="${max}" value="${r.detail[k]}" aria-label="${name}"></meter></div>`).join("")}</div>
        ${r.penalite?`<small>−${r.penalite} points · ${esc(r.alerte)}</small>`:""}
    </section>`;
}
export function scoreProofs(r,meta,link,group){
    const usage=r.kind==="spot"?"l’accueil ou la tolérance des vans et camping-cars":"la présence et l’accessibilité du service";
    return `<div class="trust-detail">${scoreBadge(r)} <b>Historique brut · ${r.historique??"—"}</b>
    <p>${esc(r.motif)}. ${r.alerte?esc(r.alerte)+" (−"+r.penalite+" points).":""}</p>
    ${r.kind==="spot"&&!group.strong&&group.info.decision?`<p class="price-note"><b>Rapprochement à vérifier</b><br>${esc(group.info.decision)}</p>`:""}
    <p>${Object.entries(criteria).map(([k,[name,max]])=>name+" "+r.detail[k]+"/"+max).join(" · ")}</p>
    <details><summary>Comment lire la comparaison ?</summary>
    <p>La V2 évalue ${usage}. Le meilleur apport de chaque critère est retenu. Une deuxième origine apporte 10 points, une troisième 5. Les traductions d’un même site et les copies identiques ne se cumulent pas. La fiche VSF n’est pas une source supplémentaire.</p>
    <p>La fraîcheur mesure l’âge de la collecte web ou de la révision OSM. Elle ne garantit pas la validité actuelle de l’information. Une restriction de nuit n’exclut pas un usage en journée.</p>
    <p>Fiable à partir de 75 avec deux origines et un usage étayé. Probable à partir de 50 avec un indice d’usage. Seule une incompatibilité explicite peut motiver une étude de suppression. Aucune suppression automatique.</p>
    <p>Les rangs sont calculés séparément pour les spots et les services avant filtrage. L’ancien score n’est pas sur 100. Calcul local du ${new Date(meta.date_moteur).toLocaleDateString("fr-FR")}.</p></details>
    ${exploration(r)}
    ${r.exploration?.etat==="sans_preuve"?link(r.exploration.url,"Consulter le site exploré →"):""}
    <h3>Sources examinées · ${r.sources.length}</h3>
    ${r.sources.map(s=>{
        const parts=Object.entries(s.apports).map(([k,n])=>criteria[k][0]+" +"+n);
        return `<section class="source-card"><b>${link(s.url,s.origine==="osm"?"OpenStreetMap · "+s.ref:s.producteur?"DATAtourisme · "+s.producteur:s.titre?"Exploration · "+s.origine:s.ref+" · "+s.origine)}</b>
        <small> · ${s.date?new Date(s.date).toLocaleDateString("fr-FR"):"Date inconnue"}</small>
        ${s.titre?`<p><b>${esc(s.titre)}</b></p>`:""}
        <p>${esc(s.motif)}${s.exclusion||s.reserve?" · "+esc(s.exclusion||s.reserve):""}</p>
        <blockquote>${esc(s.extrait)}</blockquote>
        <small>${parts.join(" · ")||"Aucun point supplémentaire"}</small>
        ${/^D\d+$/.test(s.ref)?`<button data-page="${s.ref.slice(1)}">Lire le document complet →</button>`:""}</section>`;
    }).join("")||"<p>Aucune preuve attribuable dans cet instantané.</p>"}</div>`;
}
