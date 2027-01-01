import test from "node:test";
import assert from "node:assert/strict";
import {proposals} from "../frontend/propositions.js";
import {sheetObservations} from "../frontend/observations.js";

const fact=(tag,champ,services=[],indirect=[])=>({tag,champ,services,indirect});
const group=(facts,services=[])=>({info:{spot:5},spot:{id:5},strong:true,tags:{},facts,services});
const water={type:"water",id:12,linked:true};

test("les arbitrages comptent chaque champ une fois, même sans carte documentaire",()=>{
    const g=group([fact("review","Nuitée"),fact("review","Nuitée")].map(f=>({...f,documentaire:"5 €"})));
    g.moteur=[{nature:"spot",id:5,decisions:{charge:{action:"arbitrer"},gps:{action:"arbitrer"},
        website:{action:"attendre"}}}];
    const sheet=sheetObservations(proposals([g])[0]);
    assert.deepEqual(sheet.tags,{review:2,pending:1});
    assert.equal(sheet.filters.review,2);
});

test("G928 affiche le tarif une fois par site et conserve la preuve antérieure",()=>{
    const url="https://tourisme.example/aire";
    const old={...fact("review","Stationnement FR"),url,document:928,documentaire:"Payant du 15 juin au 30 septembre",
        extrait:"Aire ouverte toute l'année, stationnement payant de 19h à 9h du 15 juin au 30 septembre, gratuit hors saison."};
    const comment={...old,champ:"Stationnement saisonnier",documentaire:"Saison et heures concordantes en français"};
    const proof={...old,champ:"Tarification",field:"pricing",document:"W2",short:true,
        documentaire:"Payant",extrait:"stationnement payant de 19h à 9h du 15 juin au 30 septembre, gratuit hors saison"};
    const [item]=proposals([group([old,comment,proof,{...proof,document:"W1",url:"https://other.example/aire"}])]);
    const sheet=sheetObservations(item);
    assert.deepEqual(sheet.tags,{review:2});
    assert.equal(sheet.facts[0].related[0].document,928);
    assert.equal(sheet.rows.find(row=>row.key==="pricing").facts.length,2);
    assert.equal(item.facts.length,4);
});

test("G393 sépare les 8 observations de contexte des deux enrichissements",()=>{
    const info=["Accès","Capacité totale","Adresse","Téléphone"].map(k=>fact("review",k));
    const mentions=["Eau","Vidange","Électricité","Électricité · bornes"].map(k=>({
        ...fact("review",k),metier:{cible:{type:"service",statut:"a_identifier"}}
    }));
    const g=group([...info,...mentions,{...fact("enrich","Nuitée"),documentaire:"9,50 €"},
        fact("enrich","Séjour maximal")]);
    const [item]=proposals([g]);
    const sheet=sheetObservations(item);
    assert.deepEqual(sheet.tags,{enrich:2,notes:2,mentions:4,technical:2});
    assert.deepEqual(sheet.filters,sheet.tags);
    assert.equal(sheet.facts.some(f=>f.tag==="review"),false);
    assert.equal(g.facts.filter(f=>f.tag==="review").length,8);
});

test("un champ à vérifier reste accessible à côté de la description",()=>{
    const [item]=proposals([group([fact("review","Nuitée"),fact("review","Tables"),
        fact("review","Téléphone"),fact("conflict","Capacité totale")])]);
    const sheet=sheetObservations(item);
    assert.deepEqual(sheet.tags,{review:1,notes:1,technical:1,conflict:1});
    assert.equal(sheet.filters.review,1);
    assert.deepEqual(sheet.facts.filter(f=>f.tag==="review").map(f=>f.champ),["Nuitée"]);
});

test("les notes d'un service ne masquent ni une décision ni une incertitude sur le lieu",()=>{
    const [item]=proposals([group([fact("review","Potabilité",[12])],[water])]);
    const sheet=sheetObservations(item);
    assert.deepEqual(sheet.filters,{notes:1});
    const record={decisions:{pricing:{action:"arbitrer"}}};
    assert.deepEqual(sheetObservations({...item,record}).filters,{notes:1,review:1});
    assert.deepEqual(sheetObservations({...item,uncertain:true}).filters,{notes:1,review:1});
});

test("une identité GPS douteuse suspend les propositions par champ et par service",()=>{
    const g=group([fact("review","Nom"),fact("service","Électricité"),fact("delete","Fermeture")]);
    g.strong=false;
    g.info.gps_alert="Spot à 238 m";
    const items=proposals([g]);
    assert.equal(items.length,1);
    assert.equal(items[0].kind,"spot");
    assert.equal(items[0].action,"gps");
    assert.deepEqual(items[0].tags,{gps:1});
    assert.equal(items[0].facts.length,3);
    const sheet=sheetObservations(items[0]);
    assert.equal(sheet.filters.gps,1);
    assert.equal(sheet.filters.review,undefined);
    assert.equal(sheet.tags.notes,1);
    assert.equal(sheet.tags.mentions,1);
    assert.equal(sheet.tags.gps,1);
});

test("une fiche par service proposé, preuves et tarif distincts du spot",()=>{
    const g=group([fact("enrich","Capacité totale"),fact("correct","Tarif de nuit"),
        fact("service","Électricité"),fact("service","Électricité"),fact("review","Électricité · prises"),
        fact("review","Électricité · prix"),fact("service","Eau")]);
    const items=proposals([g]);
    const site=items.find(x=>x.kind==="spot");
    assert.deepEqual(site.tags,{enrich:1,correct:1});
    assert.equal(site.candidates.length,2);
    assert.deepEqual(site.candidates[0].tags,{service:2,review:2});
    assert.equal(site.candidates[0].host,"identified");
    assert.equal(site.candidates[1].point,undefined);
    assert.equal(g.facts.length,7);
});
test("une référence indirecte ne confirme pas une autre fonction",()=>{
    const items=proposals([group([fact("confirm","Eau",[12]),fact("confirm","Vidange",[12],[12]),
        fact("enrich","Électricité · bornes")],[water])]);
    assert.deepEqual(items.find(x=>x.kind==="service").tags,{confirm:1});
    assert.deepEqual(items.find(x=>x.kind==="spot").tags,{review:2});
});
test("doublons et voisins publics ne déclenchent pas de création",()=>{
    for(const s of [water,{...water,linked:false,access:"public",distance:60}]){
        const items=proposals([group([fact("service","Eau"),fact("near","Eau",[12])],[s])]);
        assert.equal(items.length,1);
        assert.deepEqual(items[0].tags,{review:1,near:1});
    }
});
test("un service réservé aux clients d’un autre site ne bloque pas une proposition",()=>{
    const g=group([fact("service","Eau")],[{...water,linked:false,owner:15,access:"customers",distance:40}]);
    g.spot=null;g.strong=false;g.tags.spot=1;
    const items=proposals([g]);
    assert.deepEqual(items.map(x=>x.action),["new","new"]);
    assert.equal(items[0].host,"candidate");
});
test("seuls les signalements explicites et ciblés vont en suppression",()=>{
    const g=group([fact("delete","Fermeture définitive"),fact("delete","Eau",[12]),
        fact("history","Ancienne douche"),fact("delete","Vidange",[12],[12])],[water]);
    const items=proposals([g]);
    assert.deepEqual(items.filter(x=>x.action==="remove").map(x=>x.point.id).sort((a,b)=>a-b),[5,12]);
    assert.deepEqual(items.find(x=>x.action==="edit").tags,{review:1});
    const only=proposals([group([fact("delete","Fermeture définitive")])]);
    assert.deepEqual(only.filter(x=>!x.contextOnly).map(x=>x.action),["remove"]);
});
test("dossier à rattacher et historique exclus des suppressions",()=>{
    const g=group([fact("history","Eau"),fact("review","Travaux")]);
    g.spot=null;g.strong=false;
    const items=proposals([g]);
    assert.deepEqual(items.map(x=>x.action),["unassigned"]);
    assert.deepEqual(items[0].tags,{review:1});
});
