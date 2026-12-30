import {titles,titleFor,decisionTarget,decisionButton,sourceScores,decisionDetails} from "./tarifs.js?v=dt1";
import {showArea} from "./voisinage.js?v=dt1";
import {showAI,loadAI} from "./ia.js?v=4";
import {pictos} from "./pictos.js";
import {scoreCard,scoreBadge,scoreProofs} from "./fiabilite.js?v=dt1";

const $=id=>document.getElementById(id);
const esc=value=>String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const date=value=>value?new Date(value).toLocaleDateString("fr-FR",{day:"numeric",month:"short",year:"numeric"}):"Date inconnue";
const host=url=>{if(url?.startsWith("/api/vsf/datatourisme/"))return "DATAtourisme";try{return new URL(url).hostname.replace(/^www\./,"");}catch{return "Source non identifiée";}};
const glyphs={
    share:"M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-2 2 M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l2-2",
    docs:"M6 2h8l5 5v15H5V2z M14 2v6h5 M9 12h6 M9 16h6",
    map:"M2 5l7-3 6 3 7-3v17l-7 3-6-3-7 3z M9 2v17 M15 5v17",
    vsf:"M12 22S4 14 4 9a8 8 0 0 1 16 0c0 5-8 13-8 13z M9 9a3 3 0 1 0 6 0a3 3 0 1 0-6 0",
    services:"M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    arrow:"M9 5l7 7-7 7", back:"M15 5l-7 7 7 7",
    price:"M18 5a8 8 0 1 0 0 14 M3 10h11 M3 14h10",
    time:"M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18 M12 7v5l3 2",
    info:"M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18 M12 11v5 M12 8v.2",
    calendar:"M4 5h16v16H4z M4 10h16 M8 3v4 M16 3v4",
    parking:"M4 3h16v18H4z M10 17V7h3a3 3 0 0 1 0 6h-3",
    phone:"M4 3h4l2 5-2 2a14 14 0 0 0 6 6l2-2 5 2v4q-1 2-5 1A20 20 0 0 1 3 8q-1-4 1-5z",
    link:"M14 4h6v6 M12 12l8-8 M18 14v6H4V6h6",
    more:"M4 7h16 M4 12h16 M4 17h16",
};
const icon=k=>`<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${glyphs[k]||glyphs.info}"/></svg>`;
function kindIcon(type){
    const pic=pictos[type];
    return pic?`<span class="kind-icon" style="background:${pic[0]}"><svg viewBox="0 0 128 128" fill="white" aria-hidden="true"><path fill-rule="evenodd" d="${pic[1]}"/></svg></span>`:`<span class="kind-icon">${icon("vsf")}</span>`;
}
const translate={yes:"Oui",no:"Non",unknown:"Inconnu",paid:"Payant",free:"Gratuit",included:"Inclus",public:"Public",customers:"Réservé aux clients"};
function display(v){
    if(v==null||v===""||Array.isArray(v)&&!v.length)return "";
    if(Array.isArray(v))return v.join(" · ");
    if(typeof v==="boolean")return v?"Oui":"Non";
    if(String(v)==="24/7")return "24 h/24 · 7 j/7";
    return Object.hasOwn(translate,v)?translate[v]:String(v).replace(/^(\d+) days?$/,"$1 j").replace(/^(\d+) hours?$/,"$1 h");
}
const coords=p=>p?.lat!=null&&p?.lon!=null?Number(p.lat).toFixed(6)+", "+Number(p.lon).toFixed(6):"";
const address=t=>[t["addr:street"],t["addr:postcode"],t["addr:city"]||t.city].filter(Boolean).join(" · ");
const missing='<span class="blank">Non renseigné</span>';
const absent='<span class="no-data" title="Aucune information relevée dans cette source">—</span>';
const unread='<span class="blank">Non lu</span>';
const alias={
    "Forfait camping-car":"charge","Forfait journalier":"charge","Tarif traduit":"charge","Prix anglais":"charge",
    "Stationnement":"pricing","Stationnement saisonnier":"pricing","Accès":"barrier","Accès camping-car":"barrier",
    "Ouverture":"hours","Fermeture":"hours","Fermeture de nuit du terrain":"hours","Hauteur maximale":"height",
    "Tarif électricité":"charge","Tarif vidange":"charge","Période de la borne":"seasonal","Borne 24 h/24":"hours",
    "Tables":"tables","Abri":"covered","Tarif de nuit":"charge","Nuitée":"charge","Stationnement gratuit":"pricing","Capacité totale":"capacity",
    "Places camping-cars":"motorhomes","Séjour maximal":"maxstay","Durée de stationnement":"maxstay",
    "Durée indiquée":"maxstay","Durée autorisée":"maxstay","Zone bleue":"maxstay",
    "Ouverture 24 h/24":"hours","Dates d’ouverture":"seasonal","Ouverture annuelle":"seasonal",
    "Site web":"website","Téléphone":"phone","Adresse":"address","Disponibilité · Eau":"water",
    "Disponibilité · Électricité":"electricity","Eau":"water","Électricité":"electricity","Vidange":"dump",
    "Douche":"shower","Toilettes":"toilets","Poubelle":"trash","Table de pique-nique":"picnic",
    "Longueur maximale":"length","Réservation":"reservation","Potabilité":"potable",
    "Électricité · prix":"charge","Électricité · prises":"sockets","Vidange · nature":"dumpType",
};
const osmFields={charge:"charge",pricing:"fee",hours:"opening_hours",maxstay:"maxstay",height:"maxheight",seasonal:"seasonal",
    name:"name",description:"description",capacity:"capacity",website:"website",phone:"phone",access:"access",
    water:"drinking_water",electricity:"power_supply",dump:"sanitary_dump_station",shower:"shower",toilets:"toilets",
    trash:"waste_basket",picnic:"picnic_table",reservation:"reservation",length:"maxlength",width:"maxwidth",weight:"maxweight",
    surface:"surface",overnight:"motorhome:overnight",shade:"shade",barrier:"barrier",wheelchair:"wheelchair",covered:"covered",
    hot:"hot_water",tables:"table_count",waste:"waste",grey:"sanitary_dump_station:grey_water",
    chemical:"sanitary_dump_station:chemical_toilet",surcharge:"power_supply:fee",conditional:"charge:conditional",output:"power_supply:output"};
const serviceFields={water:[["potable","Potabilité"],["hot","Eau chaude"]],
    shower:[["hot","Eau chaude"]],electricity:[["surcharge","Facturation séparée"],["output","Puissance"]],
    dump:[["grey","Eaux grises"],["chemical","Cassettes chimiques"]],
    picnic_table:[["tables","Nombre de tables"],["covered","Abri"],["shade","Ombrage"]],trash:[["waste","Déchets acceptés"]]};
const equipment=new Set(["water","electricity","dump","toilets","shower","trash","picnic"]);
const sections={
    practical:"Informations pratiques",identity:"Fiche et localisation",notes:"Éléments pour la description",
    mentions:"Mentions de services à vérifier",technical:"Rapprochement et données techniques"
};
const folded=["mentions","technical"];
const richKeys=new Set(["created","locale","origin","originId","score","adminScore","creator","editor","paidFlag","restrictedFlag","proximity","subtype"]);
function rowsFor(service,facts,p,draft,preview){
    const rows=[];
    function add(section,fields){
        for(const [key,label,picto] of fields)rows.push({key,label,picto,section,facts:[]});
    }
    const category=["category",service?"Type de service":"Catégorie","services"];
    add("practical",[
        ...(draft?[category]:[]),["charge","Tarif","price"],["pricing","Tarification","price"],
        ["hours","Horaires et restrictions","time"],["seasonal","Saison d’ouverture","calendar"],
        ...(service?[["access","Conditions d’accès"]]:[["maxstay","Durée maximale","time"],["height","Hauteur maximale"]])]);
    add("identity",[["name","Nom","vsf"],...(draft?[]:[category]),["gps","Coordonnées GPS","map"],
        ["website","Site web","link"],["description","Description","docs"]]);
    add("notes",[["capacity","Capacité","parking"],["wheelchair","Accessibilité PMR"],["conditional","Tarif conditionnel","price"],
        ...(service?serviceFields[p.type]||[]:[
            ["motorhomes","Places camping-cars","parking"],["reservation","Réservation"],["surface","Revêtement"],["barrier","Accès au lieu"],
            ["length","Longueur maximale"],["width","Largeur maximale"],["weight","Poids maximal"],["shade","Ombrage"]]),
        ...(service&&p.type==="electricity"?[["sockets","Nombre de prises"]]:[]),
        ...(service&&p.type==="dump"?[["dumpType","Type de vidange"]]:[])]);
    add("technical",[["address","Adresse","vsf"],["phone","Téléphone","phone"]]);
    if(p.id)add("technical",[
        ...(service?[["owner","Spot de rattachement","vsf"],["subtype","Sous-type"]]:[]),
        ["id","Identifiant"],["locale","Langue du contenu"],["origin","Origine"],["originId","Identifiant source"],
        ["score","Score de confiance"],...(!service?[["adminScore","Score administrateur"]]:[["restrictedFlag","Accès restreint · historique"],["proximity","Clés de proximité"]]),
        ["paidFlag","Payant · historique"],["created","Création","calendar"],["updated","Mise à jour","calendar"],
        ["creator","Créé par"],["editor","Modifié par"],["raw","Données d’origine"]]);
    // Les preuves hors cible restent consultables, sans alimenter la description du spot.
    facts.forEach((f,n)=>{
        const ref=f.metier?.cible;
        const mention=service?f.indirect?.includes(p.id)||ref?.fonction&&ref.fonction!==p.type:
            ref?.type==="service"||(!ref&&equipment.has(alias[f.champ]));
        let key=f.field??preview?.lignes[f.champ]??alias[f.champ];
        if(f.champ.startsWith("Capacité"))key="capacity";
        if(key==="proposal"||key==="type"||service&&equipment.has(key))key="category";
        if(key==="overnight"||f.champ==="Restriction nocturne"||f.champ.startsWith("Disponibilité · "))key="hours";
        if(!service&&f.champ==="Nuitée"&&!/€|EUR/i.test(f.documentaire))key="hours";
        if(f.champ==="Configuration")key=null;
        const context=["Accueil véhicule","Sites distincts","Identité"].includes(f.champ);
        let row=!mention&&!context&&rows.find(r=>r.key===key);
        if(!row){
            const section=mention?"mentions":context?"technical":"notes";
            const extraKey=section+":"+f.champ;
            row=rows.find(r=>r.key===extraKey);
            if(!row){
                add(section,[[extraKey,f.champ,"docs"]]);
                row=rows.at(-1);
            }
        }
        row.facts.push(n);
    });
    return Object.keys(sections).flatMap(section=>rows.filter(r=>r.section===section));
}
function noteValue(point,key){
    const tag=key==="potable"?"drinking_water":osmFields[key];
    return display(point?.[key]??point?.extra?.[tag]);
}
function currentValue(p,key,hasDetails,link){
    if(!p)return '<span class="blank">À préciser</span>';
    if(!hasDetails&&richKeys.has(key))return unread;
    const t=p.extra||{};
    if(key==="raw")return hasDetails?tagList(t,"Attributs sélectionnés"):unread;
    if(key==="website"&&p.website)return link(p.website);
    if(key==="gps")return coords(p)||missing;
    if(key==="category")return esc(p.type);
    if(key==="owner"&&p.owner)return "#"+p.owner;
    if(key==="created"||key==="updated")return p[key]?date(p[key]):missing;
    if(["creator","editor"].includes(key))return p[key]?"Compte masqué":missing;
    if(key==="originId"&&p.originId==="masked")return "Identifiant masqué";
    if(key==="height"&&p.height!=null)return esc(p.height)+" m";
    if(key==="height"&&t.maxheight)return missing+`<small>Import · ${esc(t.maxheight)}</small>`;
    if(key==="phone"||key.startsWith("technical:"))return '<span class="blank">Sans champ dédié</span>';
    if(key==="address")return hasDetails?esc(address(t))||missing:unread;
    return esc(display(p[key]))||missing;
}
function tagList(values,label){
    const items=Object.entries(values);
    return `<details><summary>${label} · ${items.length}</summary>${items.map(([k,v])=>`<p><b>${esc(k)}</b> · ${esc(v)}</p>`).join("")}</details>`;
}
function osmValue(obj,row,p,link,types){
    const t=obj.tags,k=row.key;
    if(k==="raw")return tagList(t,"Tous les tags");
    if(k==="gps")return coords(obj)||absent;
    if(k==="address")return esc(address(t))||absent;
    if(k==="originId")return esc(obj.key);
    if(k==="category")return esc(types[obj.category]||obj.category)||absent;
    if(k==="updated")return obj.ts?date(obj.ts):absent;
    if(k==="website"&&t.website)return link(t.website);
    const key=k==="potable"?"drinking_water":osmFields[k];
    if(!key)return absent;
    let value=t[key];
    if(key==="phone")value??=t["contact:phone"];
    if(k==="hours"&&p?.kind==="spot"&&t["motorhome:overnight"]!=null){
        const night="Stationnement de nuit · "+display(t["motorhome:overnight"]);
        return esc([display(value),night].filter(Boolean).join(" · "));
    }
    const change=obj.vsf.find(v=>v.kind===p?.kind&&v.id===p?.id)?.changes?.[key];
    if(value==null&&!change)return absent;
    const text=k==="pricing"&&["yes","no"].includes(value)?(value==="yes"?"Payant":"Gratuit"):display(value);
    return `${esc(text)||absent}${change?`<small class="delta">Écart de tag · avant ${esc(change[0])}</small>`:""}`;
}
function osmDelta(obj,row,p){
    const changes=obj.vsf.find(v=>v.kind===p?.kind&&v.id===p?.id)?.changes||{};
    const attr=row.key==="potable"?"drinking_water":osmFields[row.key];
    if(row.key==="raw")return Object.keys(changes).some(k=>!Object.values(osmFields).includes(k));
    return !!attr&&Object.hasOwn(changes,attr)||row.key==="hours"&&p?.kind==="spot"&&Object.hasOwn(changes,"motorhome:overnight");
}
function sourceGroups(docs){
    const map=new Map();
    for(const d of docs){
        const domain=host(d.url);
        const key=domain==="Source non identifiée"?d.id:domain;
        if(!map.has(key))map.set(key,{domain,docs:[]});
        map.get(key).docs.push(d);
    }
    return [...map.values()];
}
// La matrice ne défile qu’horizontalement. Les titres suivent le défilement de la page.
function followPage(){
    $("backtop").hidden=window.scrollY<350;
    const table=document.querySelector(".matrix table");
    if(!table)return;
    const rect=table.getBoundingClientRect(),head=table.tHead;
    const barHeight=$("source-scroll").offsetHeight;
    const offset=Math.max(0,Math.min(barHeight-rect.top,rect.height-head.offsetHeight));
    head.style.transform="translateY("+offset+"px)";
}
window.addEventListener("scroll",followPage,{passive:true});
window.addEventListener("resize",followPage);
export function mountSheet({g,item,meta,selectedField,labels,types,pointTitle,price,link,proof}){
    const panel=$("detail"),i=g.info,p=item.point,service=item.kind==="service";
    const showNotes=location.hash==="#description";
    const draft=service&&item.action==="new",selection=service?p?.id||0:0;
    const facts=service?item.facts.filter(f=>alias[f.champ]!=="maxstay"):item.facts;
    let rows=rowsFor(service,facts,p||{type:item.serviceType},draft);
    const target=decisionTarget(item);
    const dt=g.datatourisme,dtMatch=dt?.fields;
    const serviceType=item.serviceType||p?.type;
    const equipmentProof=dt?.services?.[serviceType];
    const dtLabel=!dtMatch?"Aucun résultat associé":dt.etat==="piste"?"Piste à vérifier":
        service&&!equipmentProof?"Lieu seul":service&&p&&!p.linked?"Lien à vérifier":"Correspondance documentaire";
    const dtValues=!dtMatch?{}:service?{
        category:equipmentProof?.join(" · "),
        pricing:equipmentProof?.includes("Douches gratuites")?"Gratuit · accès à vérifier":null,
        dumpType:serviceType==="dump"?equipmentProof?.join(" · "):null
    }:dt.fields;
    const reliability=p&&g.fiabilite?.find(r=>r.kind===item.kind&&r.id===p.id);
    const loading=g.compact?null:loadAI(item);
    let preview=null,decisions=null,review={},aiStatus="Lecture locale…";
    const actions={ajouter:"Ajouter",modifier:"Modifier",conserver:"Conserver",verifier:"Vérifier"};
    let osm=null,error=false,onlyChanges=false;
    const expanded=new Set();
    const allDocs=[...(draft?g.docs.filter(d=>facts.some(f=>f.document===d.id)):g.docs),...(item.sources||[])];
    const groups=sourceGroups(allDocs);
    const origin=g.spot?(g.strong?"Spot #":"Spot possible #")+g.spot.id:g.tags.spot?"Spot candidat":"Lieu à qualifier";
    const state=item.uncertain?"Identité à vérifier":g.compact?(p?"Fiche VSF":"Création à vérifier"):draft?"Rattachement proposé · "+origin:service?(p.linked?"Service rattaché":"Service voisin"):
        g.strong?"Correspondance forte":item.action==="new"?"Nouveau spot possible":i.categorie;
    const tags={};
    const classification=f=>service&&f.indirect?.includes(p?.id)?"indirect":f.tag;
    facts.forEach(f=>{const key=classification(f);tags[key]=(tags[key]||0)+1;});
    const label=k=>k==="indirect"?"Indice indirect":labels[k]||k;
    const ordered=["correct","enrich","conflict","restrict","service","delete","history","review","confirm","near","indirect"];
    const kind=item.uncertain?(service?"Service à vérifier":"Spot à vérifier"):draft?"Nouveau service":
        p?.type==="Parking CC"?"Aire camping-car":types[p?.type]||p?.type||"Lieu candidat";
    const sourceTitle=p?pointTitle(p):esc((draft&&types[item.serviceType]!==i.nom?(types[item.serviceType]||item.serviceType)+" · ":"")+i.nom);
    panel.innerHTML=`
    <div class="profile">
      <div class="profile-top">
        ${kindIcon(item.serviceType||p?.type)}
        <div class="identity">
          <div class="eyebrow">${esc(kind)} ${p?"· #"+p.id:""} <span>· ${esc(i.commune)}${g.compact?"":" · G"+esc(i.groupe)}</span></div>
          <h2>${sourceTitle}</h2>
          <div class="facts-line">
            ${p&&!g.compact?`<span class="terms">${esc(price(p)||"Tarif non renseigné")}</span>`:""}
            <button data-panel="context" class="quality">${esc(state)} ${icon("info")}</button>
            ${reliability&&!item.reliability?`<button data-panel="fiabilite" aria-haspopup="dialog" title="Fiabilité V2 et preuves">${scoreBadge(reliability)}</button>`:""}
            ${p?.distance!=null?`<span>${p.distance} m de la source</span>`:""}
          </div>
        </div>
        <div class="profile-actions">
          ${g.moteur?.length?'<button data-panel="moteur" aria-haspopup="dialog">'+icon("info")+' Décisions du moteur</button>':""}
          ${loading?`<button data-panel="ia" aria-haspopup="dialog">${icon("info")} Voir l’envoi IA</button>`:""}
          ${dt?`<button data-panel="datatourisme" class="dt-button" aria-haspopup="dialog">${icon("docs")} DATAtourisme · ${dtLabel}</button>`:""}
          ${allDocs.length?`<button data-panel="sources">${icon("docs")} Sources · ${allDocs.length}</button>`:""}
          <button id="copy" aria-label="Copier le lien" title="Copier le lien">${icon("share")}</button>
        </div>
      </div>
      ${item.reliability?scoreCard(reliability,meta.fiabilite):""}
      <div class="overview">
        ${item.owner?`<button data-target="${esc(item.owner.record.id)}">${icon("back")} ${esc(item.owner.g.info.nom)}</button>`:
            service&&!g.compact?'<button data-service="0">'+icon("back")+' '+esc(origin)+'</button>':""}
        ${ordered.filter(k=>tags[k]).map(k=>`<button class="tag ${k}" data-jump="${k}" title="Atteindre la prochaine observation de ce type">${label(k)} · ${tags[k]}</button>`).join("")}
        ${g.events.length?`<button data-panel="context" class="tag history">Registre · ${g.events.length}</button>`:""}
        ${!facts.length?'<span class="muted">Aucune observation directement associée</span>':""}
      </div>
      ${item.children?.length?`<div class="new-services"><strong>Services du lieu</strong>
        ${item.children.map(c=>`<button data-target="${esc(c.record.id)}">${esc(types[c.serviceType]||c.record.name)}${c.point?" #"+esc(c.point.id):" · à vérifier"} →</button>`).join("")}</div>`:""}
      ${item.candidates?.length?`<div class="new-services"><strong>Services proposés</strong>
        ${item.candidates.map(c=>`<button data-candidate="${esc(c.serviceType)}">${esc(types[c.serviceType])} →</button>`).join("")}</div>`:""}
      ${item.related?.length?`<div class="new-services related"><strong>Observations sur des services existants</strong>
        ${item.related.map(c=>`<button data-service="${c.point.id}">${esc(types[c.serviceType])} #${c.point.id} →</button>`).join("")}</div>`:""}
    </div>
    <div id="area"></div>
    <div class="matrix-tools">
        <div class="segment"><button data-mode="all" aria-pressed="true">Tous les champs</button><button data-mode="changes" aria-pressed="false">À examiner</button></div>
        <button class="note-jump" data-notes hidden>${icon("docs")} Éléments pour la description</button>
        <div class="slide" hidden><button data-slide="-1" aria-label="Colonne précédente">${icon("back")}</button><button data-slide="1" aria-label="Colonne suivante">${icon("arrow")}</button></div>
    </div>
    <div id="source-scroll" tabindex="0" aria-label="Faire défiler les colonnes des sources" hidden><div></div></div>
    <div class="matrix" tabindex="0" aria-label="Champs VSF comparés aux sources"></div>`;
    showArea($("area"),item,pointTitle);
    const matrix=panel.querySelector(".matrix");
    const bar=$("source-scroll");
    const modal=$("inspect");
    function dialog(title,content){
        $("inspect-title").textContent=title;
        $("inspect-body").innerHTML=content;
        if(!modal.open)modal.showModal();
        modal.scrollTop=0;
        $("inspect-body").onclick=null;
    }
    function documents(docs){
        return docs.map(d=>d.short?`<section class="source-card"><b>${esc(d.id)} · ${date(d.date)}</b>
            <p>${link(d.url,d.url.startsWith("/")?"DATAtourisme":d.url)}</p><p>${esc(d.extrait)}</p></section>`:
            `<section class="source-card"><b>Document ${d.id} · ${esc(d.lang?.toUpperCase())} · ${date(d.date)}</b>
            <p>${link(d.url)} · ${coords(d)}</p><p>${esc(d.extrait)}</p>
            <div class="sources"><button data-page="${d.id}">Texte intégral</button><a href="/api/documents/${d.id}/raw" download>Archive ↓</a></div></section>`).join("");
    }
    function info(which){
        if(which==="datatourisme"&&dt){
            const data=dtMatch?`<h3>${esc(dt.fields.name)}</h3>
                <p><b>${dtLabel}</b> · ${esc(dt.motif)} · ${dt.distance} m du point documentaire${p&&p.lat!=null?" · "+Math.round(111195*Math.hypot(p.lat-dt.position.lat,(p.lon-dt.position.lon)*Math.cos(p.lat*Math.PI/180)))+" m de la fiche VSF":""}</p>
                <p>${esc(dt.producteur)} · Mis à jour le ${date(dt.maj)} · ${esc(dt.identifiant)}</p>
                ${dt.etat==="piste"||p&&(!g.strong||service&&!p.linked)?'<p class="price-note">Le rattachement à la fiche reste à vérifier. Aucun point de fiabilité ajouté.</p>':""}
                ${service?`<p class="price-note">${equipmentProof?"Équipement signalé · "+esc(equipmentProof.join(" · ")):"Aucune mention ciblée de cet équipement."} Les coordonnées et les conditions du lieu ne sont pas attribuées au service.</p>`:""}
                <p>${esc(dt.fields.address)} · ${esc(dt.fields.gps)}</p>
                ${dt.fields.website?link(dt.fields.website,dt.fields.website):""}
                ${dt.fields.seasonal?`<h3>Saison du lieu</h3><p>${[].concat(dt.fields.seasonal).map(esc).join("<br>")}</p>`:""}
                ${dt.fields.description?`<blockquote>${esc(dt.fields.description)}</blockquote>`:""}
                ${dt.equipements.length?`<h3>Équipements déclarés par le lieu</h3><p>${esc(dt.equipements.join(" · "))}</p>`:""}
                ${dt.famille_web?`<p>Origine commune présumée avec le Web · ${esc(dt.origine)}. Une seule confirmation par origine.</p>`:""}
                <p>${link(dt.url,"Fiche JSON archivée")} · ${link(dt.uri,"Identifiant DATAtourisme")}</p>`:
                "<p>Aucune correspondance suffisamment précise pour ce dossier. Le score reste inchangé.</p>";
            dialog("DATAtourisme · G"+i.groupe,`<div class="trust-detail">${data}<small>Collecte locale du ${date(dt.collecte)} · DATAtourisme</small></div>`);
        }else if(which==="fiabilite"){
            dialog("Fiabilité V2 · "+(service?"Service":"Spot")+" #"+p.id,scoreProofs(reliability,meta,link,g));
        }else if(which==="moteur"){
            const targets=target?[target,...g.moteur.filter(t=>t!==target)]:g.moteur;
            dialog("Décisions du moteur · G"+i.groupe,decisionDetails(targets,null,types,link,meta));
        }else if(which==="ia"){
            showAI(item,loading);
        }else if(which==="context"){
            if(g.compact)return dialog("Identification du lieu",`<h3>${esc(i.nom)}</h3>
                <p>${esc(i.commune)} · ${coords({lat:i.latitude,lon:i.longitude})}</p><p>${esc(i.decision)}</p>
                ${service&&!p?"<p>La position du lieu ne confirme pas celle du service.</p>":""}
                ${(item.record.matches||[]).map(m=>`<p>${pointTitle(m)} #${esc(m.id)}${m.distance!=null?" · "+esc(m.distance)+" m":""}</p>`).join("")}`);
            dialog("Rapprochement · G"+i.groupe,`<h3>${esc(i.nom)}</h3><p>${esc(i.commune)} · ${coords({lat:i.latitude,lon:i.longitude})}</p><p>${link(i.source)}</p>
            <p>${esc(i.decision)}</p>
            <p>Les distances sont mesurées depuis les pages du dossier. Les libellés de changement sont des propositions à vérifier.</p>
            ${service?"<p>Le voisinage ne prouve pas l’appartenance au spot. Les indices indirects décrivent un autre type d’équipement.</p>":""}
            ${g.events.map(e=>`<p class="historyNote">Service #${esc(e.ancien_service)} ${e.conserve?"fusionné avec #"+esc(e.conserve):"retiré sans cible"} dans le voisinage du dossier.</p>`).join("")}
            ${g.facts.filter(f=>f.tag==="history").map(f=>proof(f,false,0)).join("")}
            <h3>Autres spots dans les 2 km · ${g.neighbors.length}</h3>
            ${g.neighbors.map(s=>`<p>#${s.id} · ${esc(s.name||s.type)} · ${s.distance} m</p>`).join("")}`);
        }else if(which==="sources"){
            dialog("Sources du dossier",`<p>Les pages d’un même domaine sont regroupées par défaut. Les traductions peuvent reprendre la même information.</p>${documents(allDocs)}`);
        }
    }
    function osmInfo(obj){
        const ref=obj.vsf.find(v=>v.kind===p?.kind&&v.id===p?.id);
        dialog("OpenStreetMap · "+obj.key,`<p>${link("https://www.openstreetmap.org/"+obj.key.replace(":","/"),obj.key)} · version ${obj.version} · ${date(osm.date)}</p>
            ${obj.reasons.map(txt=>"<p>"+esc(txt)+"</p>").join("")}
            ${Object.entries(ref?.changes||{}).map(([field,[before,after]])=>`<p class="delta">${esc(field)} · ${esc(before)} → ${esc(after)}</p>`).join("")}
            <p>Les valeurs VSF et OSM peuvent avoir la même origine. Le tarif du site ne détermine pas celui des services.</p>
            ${tagList(obj.tags,"Tous les tags")}<p>© Contributeurs OpenStreetMap · ODbL</p>`);
    }
    function factCell(f,n,note){
        const tag=classification(f);
        const caption=note&&tag==="correct"?"Écart":note&&tag==="enrich"?"Extrait":label(tag);
        const d=allDocs.find(doc=>doc.id===f.document);
        const context=f.short&&f.extrait&&f.extrait!==f.documentaire&&["pricing","access","hours","seasonal","charge"].includes(f.field);
        const ref=[d?.lang?.toUpperCase(),f.document].filter(Boolean).join(" · ");
        return `<button class="match ${tag}" data-fact="${n}"${note?" data-note":""} title="Voir la preuve du document ${f.document}">
            <span class="signal">${esc(caption)}<small>${esc(ref)} ${icon("arrow")}</small></span>
            <strong>${esc(f.documentaire)}</strong>${context?`<small class="proof-context">${esc(f.extrait)}</small>`:""}</button>`;
    }
    function decisionKey(row){
        if(row.key==="category"&&preview?.champs.includes("proposal"))return "proposal";
        return row.key;
    }
    function decisionCell(row){
        const key=decisionKey(row);
        if(row.section==="notes"||folded.includes(row.section)){
            return decisions?.[key]?`<button class="context-link" data-decision="${esc(key)}">Avis V4 archivé ${icon("arrow")}</button>`:absent;
        }
        const entry=decisions?.[key];
        if(!entry)return preview?.champs.includes(key)?'<span class="ai-pending">Non analysé</span>':absent;
        const value=entry.action==="verifier"?"":display(entry.valeur);
        const title=key==="proposal"&&entry.action==="ajouter"?"Ajouter un candidat":actions[entry.action];
        return `<button class="ai-decision ${esc(entry.action)}" data-decision="${esc(key)}" aria-haspopup="dialog">
            <span>${esc(title)} ${icon("arrow")}</span>${value?`<strong>${esc(value)}</strong>`:""}
            ${review[key]?'<small>Réserve à lire</small>':""}</button>`;
    }
    function baseline(row){
        const key=row.key;
        if(g.compact){
            const decision=item.record.decisions[key];
            if(p&&decision?.actuel!=null)return esc(display(decision.actuel));
            if(key==="gps")return (service&&!p?"Lieu · ":"")+coords(item.record);
            if(key==="category"&&service)return esc(types[item.serviceType]||item.serviceType);
            if(!p)return "";
            if(!["name","category","id","owner"].includes(key))return unread;
        }
        if(row.section==="notes")return esc(noteValue(p,key));
        if(row.section==="mentions")return "";
        if(key==="category"&&service)return esc(types[item.serviceType]||item.serviceType);
        return currentValue(p,key,meta.detail_version,link);
    }
    function reviewDecision(row){
        const d=item.record?.decisions[row.key];
        if(!d||!g.compact)return decisionButton(target,row.key);
        const label={ajouter:"Ajouter",modifier:"Modifier",conserver:"Conserver",arbitrer:"À vérifier"};
        return `<button class="price-choice ${esc(d.action)}" data-reading="${esc(row.key)}"><span>${esc(label[d.action])} ›</span></button>`;
    }
    function sectionHeading(section,num){
        const title=sections[section];
        const content=folded.includes(section)?
            `<button data-fold="${section}" aria-expanded="${expanded.has(section)}">${icon("arrow")} ${title}</button>`:
            `<span>${title}</span>`;
        return `<tr class="category" data-section="${section}"><th scope="rowgroup" colspan="${num}">${content}</th></tr>`;
    }
    function render(){
        const left=matrix.scrollLeft;
        const objects=osm?.items||[];
        const num=g.compact?1+groups.length:2+groups.length+Math.max(1,objects.length)+(dtMatch?1:0);
        const filtered=rows.filter(row=>{
            if(g.compact&&!row.facts.length&&!item.record.decisions[row.key]&&
                !(row.key==="gps"&&coords(item.record))&&!(p&&["name","category","id","owner"].includes(row.key)))return false;
            if(row.section==="notes"&&!item.record?.decisions[row.key]&&!dtValues[row.key]&&!row.facts.length&&!noteValue(p,row.key)&&
                !objects.some(o=>o.mode==="objet"&&noteValue({extra:o.tags},row.key)))return false;
            return !onlyChanges||
            ["arbitrer","ajouter","modifier"].includes((g.compact?item.record:target)?.decisions[row.key]?.action)||preview?.champs.includes(decisionKey(row))||row.facts.some(n=>facts[n].tag!=="confirm"||classification(facts[n])==="indirect")||
            objects.some(o=>osmDelta(o,row,p));
        });
        panel.querySelector("[data-notes]").hidden=!filtered.some(r=>r.section==="notes");
        const docHeaders=groups.map((s,idx)=>`<th scope="col" class="web"><button data-doc="${idx}">
            ${icon("docs")}<span>${esc(s.domain)}
            <small>${esc([s.docs.length>1?s.docs.length+" pages":"",s.docs.map(d=>d.lang?.toUpperCase()).filter(Boolean).join(" / "),date(s.docs[0].date)].filter(Boolean).join(" · "))}</small></span></button></th>`).join("");
        const dtHeader=dtMatch?`<th scope="col" class="dt-heading"><button data-dt>${icon("docs")}<span>DATAtourisme
            <small>${dtLabel} · ${date(dt.maj)}</small><small>${esc(dt.producteur)}</small></span></button></th>`:"";
        const osmHeaders=objects.map((o,idx)=>`<th scope="col" class="osmh"><button data-osm="${idx}">${icon("map")}<span>OpenStreetMap
            <small>${o.mode==="indice"?"Mention sur site · ":o.mode==="ancien"?"Ancienne fonction · ":""}${esc(o.key)} · v${o.version}</small></span></button></th>`).join("")||
            `<th scope="col" class="osmh"><div>${icon("map")}<span>OpenStreetMap<small>${error?"Source indisponible":osm?"Aucun lien direct":"Lecture en cours…"}</small></span></div></th>`;
        let section="";
        const body=filtered.map(row=>{
            const heading=row.section!==section?sectionHeading(row.section,num):"";
            section=row.section;
            const note=section==="notes";
            const hidden=folded.includes(section)&&!expanded.has(section);
            const sourceCells=groups.map(group=>{
                const matches=row.facts.filter(n=>group.docs.some(d=>d.id===facts[n].document));
                let text=matches.map(n=>factCell(facts[n],n,note)).join("");
                if(!text&&row.key==="gps"&&!service&&!target?.decisions.gps?.valeurs.length){
                    const positions=[...new Set(group.docs.map(coords).filter(Boolean))];
                    text=positions.map(esc).join("<br>");
                }
                const score=sourceScores(target,row.key,group.docs.map(d=>"D"+d.id),!text);
                return `<td class="document-cell">${text||(!score?absent:"")}${score}</td>`;
            }).join("");
            const oCells=objects.map((o,idx)=>{
                if(note&&o.mode!=="objet")return `<td>${absent}</td>`;
                const shared=service&&Object.hasOwn(titles,row.key)&&(o.mode!=="objet"||o.key===g.spot?.originId);
                const derived=Object.hasOwn(titles,row.key)&&!o.tags[osmFields[row.key]];
                const score=sourceScores(target,row.key,[o.key],shared||derived);
                if(shared)return `<td class="osm-cell">${score||'<small class="muted">Aucune donnée propre au service</small>'}</td>`;
                const delta=osmDelta(o,row,p);
                if(row.key==="hours"&&target?.decisions.seasonal?.valeurs.some(c=>
                    c.preuves.some(v=>v.source.ref===o.key&&v.source.tag==="opening_hours"))){
                    return '<td class="osm-cell"><small class="muted">Voir Saison d’ouverture</small></td>';
                }
                const raw=derived&&score&&!delta?"":osmValue(o,row,p,link,types);
                return `<td class="osm-cell${delta?" changed":""}">${raw}${score}${delta?`<button data-osm="${idx}">Voir l’écart →</button>`:""}</td>`;
            }).join("")||`<td>${absent}</td>`;
            const dtRaw=dtValues[row.key];
            const dtScore=dtMatch?sourceScores(target,row.key,[dt.ref],false):"";
            const dtText=dtRaw?[].concat(dtRaw).map(v=>
                `<button class="dt-detail" data-dt>${esc(display(v))}</button>`).join(""):absent;
            const dtCell=dtMatch?`<td class="dt-cell">${dtText}${dtScore}</td>`:"";
            const value=baseline(row);
            return heading+`<tr class="${row.key===selectedField?"selected-field":""}" data-group="${section}" data-field="${esc(row.key)}"${hidden?" hidden":""}><th scope="row"><div class="field-name">${icon(row.picto)} ${esc(row.label)}</div>
                ${value?`<div class="field-value">${value}</div>`:""}${reviewDecision(row)}</th>${sourceCells}${dtCell}${g.compact?"":oCells+'<td class="ai-cell">'+decisionCell(row)+"</td>"}</tr>`;
        }).join("");
        const heading=p?"Fiche VSF":item.action==="new"?"Fiche proposée":"Sans fiche VSF";
        const subtitle=item.uncertain?"Identité à vérifier":p?(meta.source==="production"?"Production · "+new Date(meta.date).toLocaleString("fr-FR",{dateStyle:"short",timeStyle:"short"}):"Copie Docker · "+date(meta.date)):item.action==="new"?"Création à vérifier":"Rattachement à vérifier";
        matrix.innerHTML=`<table style="--cols:${num}" aria-label="Fiche et sources">
            <thead><tr><th scope="col" class="baseline"><div>${icon("vsf")}<span>${heading}<small>${subtitle}</small></span></div></th>${docHeaders}${dtHeader}${g.compact?"":osmHeaders+`<th scope="col" class="ai-heading"><button data-ai-preview>${icon("info")}<span>Décision IA<small>${esc(aiStatus)}</small></span></button></th>`}</tr></thead>
            <tbody>${body||`<tr><td colspan="${num}" class="empty">Aucun champ à examiner. Choisissez « Tous les champs » pour voir la fiche complète.</td></tr>`}</tbody></table>
            <div class="footnote"><p>— Aucune valeur relevée dans cette source. Les éléments du site ne s’appliquent pas nécessairement à chacun de ses services.</p>
            ${osm?.nearby?.length&&!objects.length?`<p>Voisins OSM à vérifier · ${osm.nearby.map(o=>link("https://www.openstreetmap.org/"+o.key.replace(":","/"),o.name||o.key)+" · "+o.distance+" m").join(" / ")}</p>`:""}
            ${g.compact?"":`<p>© Contributeurs OpenStreetMap · ODbL · ${osm?date(osm.date):"Extrait Bretagne"}</p>`}</div>`;
        matrix.scrollLeft=left;
        updateArrows();
        followPage();
    }
    function updateArrows(){
        const slide=panel.querySelector(".slide");
        if(!slide)return;
        const max=matrix.scrollWidth-matrix.clientWidth;
        slide.hidden=max<2;
        bar.hidden=max<2;
        bar.firstElementChild.style.width=matrix.scrollWidth+"px";
        if(bar.scrollLeft!==matrix.scrollLeft)bar.scrollLeft=matrix.scrollLeft;
        slide.firstElementChild.disabled=matrix.scrollLeft<2;
        slide.lastElementChild.disabled=matrix.scrollLeft>=max-2;
    }
    matrix.onscroll=updateArrows;
    bar.onscroll=()=>{if(!bar.hidden&&bar.offsetWidth)matrix.scrollLeft=bar.scrollLeft;};
    const observer=new ResizeObserver(()=>{
        if(!matrix.isConnected)return observer.disconnect();
        updateArrows();
        followPage();
    });
    observer.observe(matrix);
    function navigate(el){
        if(!el)return;
        const bounds=matrix.getBoundingClientRect();
        const wanted=el.getBoundingClientRect();
        window.scrollBy(0,wanted.top-bar.offsetHeight-matrix.querySelector("thead").offsetHeight-5);
        if(el.matches(".match")){
            matrix.scrollLeft+=wanted.left-bounds.left-matrix.querySelector(".baseline").offsetWidth-8;
            el.focus({preventScroll:true});
        }else matrix.scrollLeft=0;
    }
    function mode(changes){
        onlyChanges=changes;
        panel.querySelectorAll("[data-mode]").forEach(b=>b.setAttribute("aria-pressed",String((b.dataset.mode==="changes")===changes)));
        render();
    }
    function toggleSection(section){
        if(expanded.has(section))expanded.delete(section);
        else expanded.add(section);
        matrix.querySelector(`[data-fold="${section}"]`).setAttribute("aria-expanded",String(expanded.has(section)));
        matrix.querySelectorAll(`[data-group="${section}"]`).forEach(row=>row.hidden=!expanded.has(section));
        followPage();
    }
    const jumps={};
    panel.querySelector(".profile").onclick=async e=>{
        const jump=e.target.closest("[data-jump]")?.dataset.jump;
        if(jump){
            if(onlyChanges)mode(false);
            const matches=matrix.querySelectorAll(".match."+jump);
            if(!matches.length)return;
            jumps[jump]=((jumps[jump]??-1)+1)%matches.length;
            const match=matches[jumps[jump]],row=match.closest("tr");
            if(row.hidden)toggleSection(row.dataset.group);
            navigate(match);
        }
        const trigger=e.target.closest("[data-panel]");
        if(trigger)info(trigger.dataset.panel);
        if(e.target.closest("#copy")){
            const button=$("copy");
            try{await navigator.clipboard.writeText(location.href);button.textContent="Lien copié";}
            catch{button.textContent="Copier l’adresse";}
            setTimeout(()=>button.innerHTML=icon("share"),1600);
        }
    };
    panel.querySelector(".matrix-tools").onclick=e=>{
        if(e.target.closest("[data-notes]"))navigate(matrix.querySelector('[data-section="notes"]'));
        const modeButton=e.target.closest("[data-mode]");
        if(modeButton)mode(modeButton.dataset.mode==="changes");
        const slide=e.target.closest("[data-slide]");
        if(slide)matrix.scrollBy({left:Number(slide.dataset.slide)*(matrix.querySelector("thead th:nth-child(2)")?.offsetWidth||0)});
    };
    matrix.onclick=e=>{
        const b=e.target.closest("button");if(!b)return;
        if(b.hasAttribute("data-dt"))info("datatourisme");
        if(b.dataset.fold)toggleSection(b.dataset.fold);
        if(b.hasAttribute("data-ai-preview"))info("ia");
        if(b.dataset.reading){
            const key=b.dataset.reading,d=item.record.decisions[key];
            dialog(titleFor(key,item.kind)||key,`<p>${esc(d.motif)}</p>
                ${d.valeurs.map(c=>`<p><b>${esc(display(c.valeur))}</b> · ${esc(c.score)}/100<br>${esc(c.refs.join(" · "))}</p>`).join("")}`);
        }
        if(b.dataset.price){
            const name=titleFor(b.dataset.price,item.kind);
            dialog(name+" · Décision du moteur",decisionDetails([target],b.dataset.price,types,link,meta));
        }
        if(b.dataset.decision){
            const key=b.dataset.decision,entry=decisions[key],row=rows.find(r=>decisionKey(r)===key);
            const refs=[...new Set(entry.preuve.match(/\bD\d+\b/g)||[])].filter(ref=>g.docs.some(d=>"D"+d.id===ref));
            dialog("Décision IA · "+row.label,`<h3>${esc(actions[entry.action])}</h3>
                ${entry.valeur?`<p>${esc(entry.valeur)}</p>`:""}
                <p>${esc(entry.motif)}</p>${review[key]?`<div class="ai-caution"><b>Réserve de relecture</b><p>${esc(review[key])}</p></div>`:""}
                <h3>Preuve citée</h3><p>${esc(entry.preuve)}</p>
                <div class="sources">${refs.map(ref=>`<button data-page="${ref.slice(1)}">Lire ${ref}</button>`).join("")}</div>
                <p class="muted">GPT-6 Luna · V4 · ${p?"Simulation":"Fiche candidate"} · Aucune modification appliquée</p>`);
        }
        if(b.dataset.fact!=null){
            const f=facts[+b.dataset.fact];
            dialog("Preuve · document "+f.document,proof(f,true,selection));
        }
        if(b.dataset.doc!=null)dialog(groups[+b.dataset.doc].domain,documents(groups[+b.dataset.doc].docs));
        if(b.dataset.osm!=null)osmInfo(osm.items[+b.dataset.osm]);
    };
    render();
    if(g.compact)return;
    const aiReady=loading.then(data=>{
        preview=data.apercu;
        const match=data.historique.find(v=>v.version==="V4"&&v.requete.input===preview.requete?.input&&
            v.requete.instructions===preview.requete.instructions);
        decisions=match?.decisions;
        review=match?.relecture||{};
        aiStatus=decisions?"Luna V4 · "+Object.keys(decisions).length+" décision"+(Object.keys(decisions).length>1?"s":""):
            preview.champs.length?"V4 · Non analysé":"V4 · Aucun écart retenu";
        rows=rowsFor(service,facts,p||{type:item.serviceType},draft,preview);
    },()=>{aiStatus="Aperçu indisponible";}).then(()=>{if(matrix.isConnected)render();});
    const query=new URLSearchParams({kind:item.kind,target:p?.id||0});
    const osmReady=fetch("/api/osm/bretagne/dossier/"+i.groupe+"?"+query,{cache:"no-store"})
        .then(r=>{if(!r.ok)throw Error();return r.json();})
        .then(data=>{osm=data;},()=>{error=true;})
        .then(()=>{if(matrix.isConnected)render();});
    if(showNotes)Promise.all([aiReady,osmReady]).then(()=>{
        if(matrix.isConnected)navigate(matrix.querySelector('[data-section="notes"]')||matrix.querySelector('[data-field="description"]'));
    });
}
