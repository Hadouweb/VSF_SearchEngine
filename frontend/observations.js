import {decisionTarget} from "./tarifs.js";

const alias={
    "Forfait camping-car":"charge","Forfait journalier":"charge","Tarif traduit":"charge","Prix anglais":"charge",
    "Stationnement":"pricing","Stationnement saisonnier":"pricing","Stationnement FR":"pricing","Accès":"barrier","Accès camping-car":"barrier",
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
const serviceFields={water:[["potable","Potabilité"],["hot","Eau chaude"]],
    shower:[["hot","Eau chaude"]],electricity:[["surcharge","Facturation séparée"],["output","Puissance"]],
    dump:[["grey","Eaux grises"],["chemical","Cassettes chimiques"]],
    picnic_table:[["tables","Nombre de tables"],["covered","Abri"],["shade","Ombrage"]],trash:[["waste","Déchets acceptés"]]};
const equipment=new Set(["water","electricity","dump","toilets","shower","trash","picnic"]);
export const sections={
    practical:"Informations pratiques",identity:"Fiche et localisation",notes:"Éléments pour la description",
    mentions:"Mentions de services",technical:"Rapprochement et données techniques"
};
function rowsFor(service,facts,p,draft){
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
        let key=f.field??alias[f.champ];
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

export const contextTags=["notes","mentions","technical"];

function sheetFacts(item,service){
    const facts=item.facts.filter(f=>!service||alias[f.champ]!=="maxstay");
    const related=new Map();
    const visible=facts.filter(f=>{
        if(f.short||f.tag==="conflict")return true;
        // Une remarque de comparaison entre traductions n'est pas un tarif.
        if(f.champ==="Stationnement saisonnier"&&/^Saison et heures concordantes/i.test(f.documentaire)
           &&facts.some(x=>x.document===f.document&&x.champ==="Stationnement FR"))return false;
        // Conserver l'ancienne capture dans le détail si la page récente cite
        // exactement le même passage, sur le même champ et à la même adresse.
        if(!f.url||!f.extrait||!["Stationnement FR","Ouverture 24 h/24"].includes(f.champ))return true;
        const current=facts.find(x=>x.short&&x.url===f.url&&x.field===alias[f.champ]&&x.extrait
            &&f.extrait.includes(x.extrait)&&(x.field==="pricing"?x.documentaire==="Payant"&&/^Payant\b/i.test(f.documentaire)
                :x.documentaire==="24 h/24"&&/24\s*h?\s*\/\s*24/i.test(f.documentaire)));
        if(!current)return true;
        if(!related.has(current))related.set(current,[]);
        related.get(current).push(f);
        return false;
    });
    return visible.map(f=>related.has(f)?{...f,related:related.get(f)}:f);
}

// Classer après le rattachement des preuves à la fiche. Une même observation
// peut concerner un service précis ou n'être qu'une mention sur le spot.
export function sheetObservations(item){
    const service=item.kind==="service",p=item.point||{type:item.serviceType};
    const facts=sheetFacts(item,service);
    const rows=rowsFor(service,facts,p,service&&item.action==="new");
    const tags={};
    const decisions=item.g.compact?item.record?.decisions:decisionTarget(item)?.decisions;
    for(const row of rows){
        const action=decisions?.[row.key]?.action;
        const pending=action==="attendre";
        const decisionTag=pending?"pending":action==="arbitrer"?"review":null;
        if(decisionTag&&item.action!=="gps")tags[decisionTag]=(tags[decisionTag]||0)+1;
        for(const n of row.facts){
            const f=facts[n];
            let tag=item.action==="gps"?"gps":item.g.info.gps_alert?"review":f.tag;
            if(service&&f.indirect?.includes(p.id))tag="indirect";
            else if(["review","gps"].includes(tag)&&contextTags.includes(row.section))tag=row.section;
            if(tag!==f.tag)facts[n]={...f,tag};
            if(tag!==decisionTag||item.action==="gps")tags[tag]=(tags[tag]||0)+1;
        }
    }
    // Garder dans les filtres les décisions sans extrait et les contrôles d'identité.
    const filters={...item.tags,...tags};
    if(item.action==="gps")filters.gps=1;
    else if(item.g.info.gps_alert)filters.review=1;
    else if(item.uncertain||Object.values(item.record?.decisions||{}).some(d=>d.action==="arbitrer"))
        filters.review=tags.review||1;
    else if(!tags.review)delete filters.review;
    return {facts,rows,tags,filters};
}
