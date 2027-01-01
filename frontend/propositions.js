// Une proposition vise une fiche. Les dossiers sont conservés comme contexte et preuves.
export const serviceTypes={water:"Eau",shower:"Douche",electricity:"Électricité",dump:"Vidange",
    toilets:"Toilettes",picnic_table:"Table de pique-nique",trash:"Poubelle"};
const equipment=new Map(Object.entries(serviceTypes).map(([type,name])=>[name,type]));
function typeOf(f){
    if(f.metier)return f.metier.cible.fonction;
    if(f.champ==="Potabilité")return "water";
    if(f.champ==="Tarif électricité")return "electricity";
    if(f.champ==="Tarif vidange")return "dump";
    return f.champ.split(" · ").map(s=>equipment.get(s)).find(Boolean);
}
function directlyReferences(f,s){
    if(f.metier)return f.metier.cible.type==="service"&&f.metier.cible.id===s.id;
    return f.services.includes(s.id)&&!f.indirect.includes(s.id)&&(!typeOf(f)||typeOf(f)===s.type);
}
function countTags(facts){
    const tags={};
    for(const f of facts)tags[f.tag]=(tags[f.tag]||0)+1;
    return tags;
}
function entry(g,action,kind,facts,fields={}){
    return {g,action,kind,facts,tags:countTags(facts),...fields};
}
export function serviceView(g,s){
    const facts=g.facts.filter(f=>!["history","service","delete"].includes(f.tag)&&directlyReferences(f,s));
    return entry(g,"edit","service",facts,{point:s,serviceType:s.type});
}
export function proposals(groups){
    const entries=[];
    for(const g of groups){
        const {facts,services}=g;
        if(g.info.gps_alert&&g.spot){
            const site=entry(g,"gps","spot",facts,{point:g.spot,candidates:[],related:[]});
            site.tags={gps:1};
            entries.push(site);
            continue;
        }
        const routed=new Set();
        const candidates=[],related=[];
        const types=new Set(facts.filter(f=>f.tag==="service").map(typeOf).filter(Boolean));
        for(const type of types){
            // Le moteur a déjà contrôlé les services publics voisins et les hôtes.
            // Garder les mentions de prix ou d’équipement avec la proposition.
            const evidence=facts.filter(f=>typeOf(f)===type&&!["near","history","delete"].includes(f.tag)
                &&!f.services.length);
            if(!evidence.some(f=>f.tag==="service"))continue;
            const conflicts=services.some(s=>s.type===type&&(s.linked||s.owner&&s.owner===g.info.spot||
                s.access==="public"&&s.distance<=500));
            if(conflicts)continue;
            const host=g.spot&&g.strong?"identified":g.tags.spot?"candidate":"uncertain";
            const proposal=entry(g,"new","service",evidence,{serviceType:type,host});
            candidates.push(proposal);
            entries.push(proposal);
            evidence.forEach(f=>routed.add(f));
        }
        for(const s of services){
            const item=serviceView(g,s);
            // Une simple proximité n’est ni une modification ni une création.
            if(item.facts.some(f=>f.tag!=="near")){
                entries.push(item);
                related.push(item);
                item.facts.forEach(f=>routed.add(f));
            }
            const remove=facts.filter(f=>f.tag==="delete"&&directlyReferences(f,s));
            if(remove.length){
                entries.push(entry(g,"remove","service",remove,{point:s,serviceType:s.type}));
                remove.forEach(f=>routed.add(f));
            }
        }
        const deletes=facts.filter(f=>f.tag==="delete"&&!f.services.length&&!typeOf(f));
        if(g.spot&&deletes.length){
            entries.push(entry(g,"remove","spot",deletes,{point:g.spot}));
            deletes.forEach(f=>routed.add(f));
        }
        const action=g.spot?"edit":g.tags.spot?"new":"unassigned";
        const remaining=facts.filter(f=>!routed.has(f)&&f.tag!=="history");
        const siteFacts=remaining.map(f=>{
            if(f.tag==="delete")return {...f,tag:"review",reason:"Identifier la fiche visée par le signalement."};
            if(f.tag==="service")return {...f,tag:"review",reason:"Vérifier le type ou un éventuel doublon avant création."};
            if(f.indirect.length&&f.tag==="confirm")return {...f,tag:"review",reason:"Mention sur le site. L’identifiant cité correspond à un autre type de service."};
            if(f.tag==="enrich"&&(typeOf(f)||/\bborne\b/i.test(f.champ)))
                return {...f,tag:"review",reason:"Vérifier le service concerné avant de lui attribuer cette information."};
            return f;
        });
        const site=entry(g,action,"spot",siteFacts,{point:g.spot,candidates,related});
        // Un dossier limité à un service ou à un retrait ne compte pas comme modification du spot.
        if(action==="edit"&&!siteFacts.length&&!g.info.gps_resolution)site.contextOnly=true;
        entries.push(site);
    }
    return entries;
}
