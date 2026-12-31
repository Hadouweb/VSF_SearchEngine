import test from "node:test";
import assert from "node:assert/strict";
import {proposals} from "../frontend/propositions.js";

const fact=(tag,champ,services=[],indirect=[])=>({tag,champ,services,indirect});
const group=(facts,services=[])=>({info:{spot:5},spot:{id:5},strong:true,tags:{},facts,services});
const water={type:"water",id:12,linked:true};

test("une identité GPS douteuse suspend les propositions par champ et par service",()=>{
    const g=group([fact("review","Nom"),fact("service","Électricité"),fact("delete","Fermeture")]);
    g.strong=false;
    g.info.gps_alert="Spot à 238 m";
    const items=proposals([g]);
    assert.equal(items.length,1);
    assert.equal(items[0].kind,"spot");
    assert.deepEqual(items[0].tags,{review:1});
    assert.equal(items[0].facts.length,3);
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
