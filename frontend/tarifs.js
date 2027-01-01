// Le moteur fournit les décisions. L'interface ne recalcule aucun score.
export const titles={capacity:"Capacité",charge:"Tarif",pricing:"Tarification",hours:"Horaires et restrictions",
    seasonal:"Saison d’ouverture",maxstay:"Durée maximale",height:"Hauteur maximale",access:"Conditions d’accès",
    name:"Nom",category:"Catégorie",gps:"Coordonnées GPS",website:"Site web"};
export const titleFor=(key,nature)=>key==="category"&&nature==="service"?"Type de service":titles[key];
const distance=c=>c.distance_m==null?"":c.distance_m.toLocaleString("fr-FR",{maximumFractionDigits:1})+" m de la position VSF";
const actions={ajouter:"Ajouter",modifier:"Modifier",conserver:"Conserver",maintenir:"Garder VSF",
    arbitrer:"À arbitrer",attendre:"En attente de la catégorie"};
export const decisionLabel=d=>d.implicite?"Confirmation implicite":actions[d.action];
const criteria={autorite:"Autorité",lieu:"Lieu",actualite:"Actualité",precision:"Précision",confirmation:"Confirmation",gps_osm:"Coordonnées GPS OSM"};
const esc=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const value=x=>esc(({free:"Gratuit",paid:"Payant",included:"Inclus",unknown:"Inconnu","24/7":"24 h/24 · 7 j/7",public:"Public",customers:"Réservé aux clients"})[x]??x??"Non renseigné");
const date=x=>new Date(x).toLocaleDateString("fr-FR");
export function satelliteLink(position){
    const text=String(position??"").trim();
    const pair=/^([+-]?\d+(?:\.\d+)?)\s*,\s*([+-]?\d+(?:\.\d+)?)$/.exec(text);
    if(!pair||Math.abs(Number(pair[1]))>90||Math.abs(Number(pair[2]))>180)return esc(text);
    const center=encodeURIComponent(pair[1]+","+pair[2]);
    const url="https://www.google.com/maps/@?api=1&map_action=map&center="+center+"&zoom=19&basemap=satellite";
    return `<a class="gps-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer"
        title="Ouvrir cette position dans Google Maps en vue satellite (nouvel onglet)">${esc(text)}<span aria-hidden="true"> ↗</span></a>`;
}
const sourceName=code=>({osm:"OSM",user:"utilisateur",other:"source externe"})[code]??"origine inconnue";
function attribution(record,key){
    if(record.vsf[key]===0)return "champ vide";
    const sources=record.origines?.[key];
    if(sources?.length)return sources.map(sourceName).join(" + ");
    if(record.defaut)return "origine supposée · "+sourceName(record.defaut);
    if(!record.origines&&record.vsf[key]!=null)return record.utilisateur?"utilisateur":"OSM";
    return "origine sans règle";
}
export function confidenceLine(record,key){
    if(!record?.vsf)return "";
    if(key==="existence")return `<small class="field-confidence">Existence VSF · ${esc(record.vsf.existence??"non lue")}</small>`;
    const original=record.vsf[key],selected=record.retenus?.[key];
    const parts=[];
    if(Object.hasOwn(record.vsf,key)){
        parts.push(`VSF · ${original==null?"non noté":esc(original)+"/100"} · ${esc(attribution(record,key))}`);
    }
    if(record.conflits?.includes(key))parts.push("Désaccord entre dossiers");
    else if(selected)parts.push(`Discovery · ${esc(selected.score)}/100${selected.action==="conserver"?" · confirmé":" · "+(key==="gps"?satelliteLink(selected.valeur):value(selected.valeur))}`);
    const history=record.historique?.[key]||[];
    const log=history.length>1?`<details class="field-confidence"><summary>Historique des scores</summary>
        ${history.slice().reverse().map(e=>`<div>${date(e.date)} · ${esc(e.score)}/100 ${esc(e.refs.join(" · "))}</div>`).join("")}</details>`:"";
    return parts.length?`<small class="field-confidence">${parts.join("<br>")}</small>${log}`:"";
}
export function decisionTarget(item){
    if(item.action==="remove")return;
    return item.g.moteur?.find(t=>t.nature===item.kind&&t.id===(item.point?.id??null)
        &&(item.kind==="spot"||t.fonction===item.serviceType));
}
export function decisionButton(target,key){
    const d=target?.decisions[key];
    if(d?.facultatif)return `<small class="muted">${esc(d.motif)}</small>`;
    if(!d?.valeurs.length)return "";
    const scores=d.valeurs.map(c=>c.score+"/100").join(" · ");
    const change=["ajouter","modifier"].includes(d.action);
    return `<button type="button" class="price-choice ${d.action}" data-price="${key}" aria-haspopup="dialog">
        <span>Moteur · ${decisionLabel(d)}</span><b>${scores} ›</b>
        ${change&&key!=="gps"?`<strong>${value(d.proposition)}</strong>`:""}</button>${change&&key==="gps"?satelliteLink(d.proposition):""}`;
}
export function ratingLine(rating,action,label="Indicatif · hors calcul"){
    if(rating?.score==null)return "";
    const detail=Object.entries(rating.detail||{}).map(([k,n])=>criteria[k]+" +"+n).join(" · ");
    const text=`Confiance ${esc(rating.score)}/100${label?" · "+esc(label):""}`;
    return action?`<button class="price-source" ${action} title="${esc(detail)}" aria-haspopup="dialog">${text} ›</button>`:
        `<small class="price-source" title="${esc(detail)}">${text}</small>`;
}
function carryLabel(key,year){
    if(!year)return "";
    return key==="charge"?"Tarif 2026 reconduit en "+year:
        key==="pricing"?"Tarification 2026 reconduite en "+year:"Reconduite en "+year;
}
export function sourceScores(target,key,refs,showValue,fact){
    const d=target?.decisions[key];
    if(!d)return "";
    const matches=p=>refs.includes(p.source.ref)&&(!fact||p.source.fact_index===fact.fact_index||
        p.source.fact_index==null&&String(p.valeur)===String(fact.documentaire));
    return d.valeurs.map(c=>{
        const proofs=c.preuves.filter(matches);
        const archive=c.archives?.find(matches)??c.remplacees?.find(matches);
        if(!proofs.length&&archive)return ratingLine(archive,`data-price="${key}"`,"Archive · hors calcul");
        if(!proofs.length)return "";
        const renewed=proofs.find(p=>p.source.reconduction);
        const carried=renewed&&d.action==="arbitrer"?"Source 2026 · à vérifier":carryLabel(key,renewed?.source.reconduction);
        const scores=proofs.map(p=>p.score);
        const show=showValue||proofs.some(p=>p.source.tag);
        const values=[...new Set(proofs.map(p=>p.valeur))];
        const gps=key==="gps"&&show?values.map(satelliteLink).join("<br>"):"";
        return `${gps}<button class="price-source" data-price="${key}" aria-haspopup="dialog">
            ${show&&key!=="gps"?"<strong>"+values.map(value).join("<br>")+"</strong>":""}${distance(c)?distance(c)+" · ":""}Confiance ${Math.max(...scores)}/100${carried?" · "+esc(carried):""} ›</button>`;
    }).join("");
}
export function factScore(target,key,f,n,alert,dtRating){
    const action=`data-fact="${n}"`;
    if(f.confidence!=null)return ratingLine({score:f.confidence},action,carryLabel(key,f.reconduction));
    if(f.fact_index!=null){
        const archived=target?.decisions[key]?.remplacees?.find(p=>p.source.fact_index===f.fact_index);
        if(archived)return ratingLine(archived,action,"Archive · hors calcul");
        const score=sourceScores(target,key,["D"+f.document],false,f);
        if(score)return score;
    }
    const rating=f.indicative??(f.url?.startsWith("/api/vsf/datatourisme/")?dtRating:null);
    return ratingLine(rating,action,alert&&!f.short?"Hors calcul · lieu à vérifier":undefined);
}
function renderProof(proof,target,link,active=true){
    const s=proof.source,osm=s.type==="osm",same=osm&&target.origine==="osm"&&s.ref===target.objet;
    const original=same?" · Origine de la fiche VSF":"";
    const stamp=osm?"Version "+esc(s.version)+" du "+date(s.revision):"Collecté le "+date(s.collecte);
    return `<div class="price-proof"><b>${link(s.url,osm?"OpenStreetMap · "+s.ref:s.producteur?"DATAtourisme · "+s.producteur:s.ref+" · "+s.origine)}</b>
        <small>Source · ${proof.score}/100 · ${stamp}${s.maj?" · Mise à jour "+date(s.maj):""}${original} · ${s.validite?"Validité · "+esc(s.validite):"Validité non datée"}</small>
        ${s.reconduction&&active?`<p>Projection pour 2027 à partir de la source de 2026. Le score reste celui de la source.</p>`:""}
        <blockquote>${esc(s.extrait)}</blockquote>
        ${proof.reserve?`<p class="price-note">${esc(proof.reserve)}</p>`:""}
        ${!osm&&/^D\d+$/.test(s.ref)?`<button data-page="${s.ref.slice(1)}">Lire le document complet →</button>`:""}</div>`;
}
function decisionDetail(target,key,link){
    const d=target.decisions[key];
    if(!d?.valeurs.length)return "";
    const change=["ajouter","modifier"].includes(d.action);
    const format=x=>key==="gps"&&x?satelliteLink(x):key==="website"&&x?link(x,x):value(x);
    return `<section class="price-detail">
        <div class="price-head"><b>${titleFor(key,target.nature)}</b><span>${decisionLabel(d)}</span></div>
        <p>VSF · ${target.id?format(d.actuel):"Fiche à créer ou à identifier"}${d.score_vsf!=null?" · "+esc(d.score_vsf)+"/100":""}${change?" → <b>"+format(d.proposition)+"</b>":""}</p>
        <p>${esc(d.motif)}${d.action==="arbitrer"?" · Aucun changement proposé.":""}</p>
        ${d.valeurs.map(c=>`<article class="price-candidate">
            <div class="price-head"><strong>${format(c.valeur)}</strong><b>${c.score}/100</b></div>
            ${distance(c)?`<small>${distance(c)}</small>`:""}
            <div class="price-parts">${Object.entries(c.detail).map(([k,n])=>`<span>${criteria[k]} <b>+${n}</b></span>`).join("")}</div>
            ${c.preuves.map(proof=>renderProof(proof,target,link)).join("")}
            ${c.archives?.length?`<p>Archives concordantes, exclues du calcul du score</p>${c.archives.map(p=>renderProof(p,target,link)).join("")}`:""}
            ${c.remplacees?.length?`<p>Source remplacée par une information plus récente, hors calcul</p>${c.remplacees.map(p=>renderProof(p,target,link,false)).join("")}`:""}
        </article>`).join("")}
    </section>`;
}
export function decisionDetails(targets,key,types,link,meta){
    return `<div class="price-details">${targets.map(t=>{
        const name=t.nature==="spot"?"Spot":types[t.fonction]||"Service à identifier";
        return `<h3>${esc(name)} ${t.id?"#"+t.id:"· "+esc(t.statut)}</h3>
            ${(key?[key]:Object.keys(titles)).map(k=>decisionDetail(t,k,link)).join("")}`;
    }).join("")}
    <details><summary>Comment lire le score ?</summary>
    <p>Le score d’existence reprend la valeur brute de VSF. Les coordonnées GPS issues d’OpenStreetMap valent 70/100. Les autres champs VSF issus d’OSM valent 55/100 et les contributions utilisateur 70/100. Si les deux sont citées, la meilleure note est retenue une seule fois. Une source externe seule reste sans note initiale.</p>
    <p>« Origine supposée » indique que la source de création de la fiche a servi de référence faute d’attribution précise. Un champ vide ou indiqué « Inconnu » vaut 0/100. Les champs masqués ou non lus restent sans note.</p>
    <p>Une source explicite peut préciser un tarif inconnu en indiquant la gratuité. Une position GPS remplace celle de VSF si son score dépasse celui de VSF et des autres positions proposées. Le rayon de 100 m passe à 200 m pour un rapprochement étendu validé par la proximité, le nom distinctif et le type de spot.</p>
    <p>En cas d’égalité GPS dans les 100 m, Discovery garde VSF si une des deux meilleures positions la retrouve à un mètre près et qu’aucune ne dépasse son score. Au-delà de 100 m, une égalité reste à vérifier.</p>
    <p>Le moteur compare aussi les contours OSM, les noms actuels et anciens, le site web et les équipements. Un camping distinct ne doit pas transformer un parking voisin. Sur un parking mixte, les emplacements réservés peuvent correspondre à une aire dédiée. En cas de doute, les données de la source restent en attente.</p>
    <p>Pour un nouveau spot, une position unique et isolée peut préremplir le brouillon. La création reste à valider. Lorsqu’un camping correspond à un parking, les changements liés attendent la validation de la catégorie. La fiche VSF d’origine reste intacte.</p>
    <p>Le score mesure les preuves d’une valeur. Le moteur retient la meilleure source selon son autorité (35), le lieu (20), l’actualité de l’information (15) et la précision (15).</p>
    <p>Une note indicative décrit un extrait hors calcul. Si le rapprochement GPS est écarté, le lieu vaut zéro et la page ne peut ni confirmer ni modifier la fiche.</p>
    <p>Deux origines concordantes ajoutent 8 points, trois en ajoutent 12 et quatre ou plus en ajoutent 15. Une fiche issue d’OSM ne compte pas comme confirmation indépendante d’OSM.</p>
    <p>Une date de collecte ne suffit pas à dater une information. Une contradiction, une unité incertaine ou un doute sur le lieu peuvent imposer un arbitrage même avec un score élevé.</p>
    <small>Calcul du ${date(meta.date_moteur)} · Extrait OSM du ${date(meta.date_osm)}</small></details></div>`;
}
