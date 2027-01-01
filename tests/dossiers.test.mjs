import test from "node:test";
import assert from "node:assert/strict";
import {integrate} from "../frontend/dossiers.js";
import {confidenceLine,decisionButton,decisionDetails,sourceScores,factScore,ratingLine,satelliteLink} from "../frontend/tarifs.js";

test("les coordonnées ouvrent leur propre vue satellite sans englober le score",()=>{
    const preuves=["48.688370, -4.077682","48.688815, -4.077301"].map((valeur,i)=>({
        valeur,score:65+i*5,source:{ref:i?"way:7":"D405"}
    }));
    const target={decisions:{gps:{valeurs:preuves.map(p=>({preuves:[p],distance_m:56.8}))}}};
    for(const p of preuves){
        const html=sourceScores(target,"gps",[p.source.ref],true);
        assert.match(html,/target="_blank" rel="noopener noreferrer"/);
        assert.match(html,/<\/a><button class="price-source" data-price="gps"/);
        assert.ok(html.includes("Confiance "+p.score+"/100"));
        const url=new URL(html.match(/href="([^"]+)"/)[1].replaceAll("&amp;","&"));
        assert.equal(url.origin,"https://www.google.com");
        assert.equal(url.searchParams.get("center"),p.valeur.replace(" ",""));
        assert.equal(url.searchParams.get("basemap"),"satellite");
        assert.equal(url.searchParams.get("map_action"),"map");
    }
    assert.match(satelliteLink("0, 0"),/<a /);
    for(const v of [null,"", "91, 1", "48, -181", "48, NaN", "1, 2<img>"]){
        assert.doesNotMatch(satelliteLink(v),/<a |<img>/);
    }
});

test("G234 montre la preuve écartée pour distance sans lui attribuer la confiance OSM",()=>{
    const target={decisions:{pricing:{valeurs:[{preuves:[{source:{ref:"way:218699617"},score:55}]}]}}};
    const f={document:234,fact_index:4,indicative:{score:50,detail:{lieu:0}}};
    const html=factScore(target,"pricing",f,2,"281,8 m");
    assert.match(html,/Confiance 50\/100 · Hors calcul · lieu à vérifier/);
    assert.match(html,/data-fact="2"/);
    assert.doesNotMatch(html,/55\/100|data-price/);
    assert.equal(ratingLine(null),"");
});

test("une note par extrait même sur une seule page, sans reprendre le bonus du moteur",()=>{
    const preuves=[60,70].map((score,fact_index)=>({score,source:{ref:"D11",fact_index}}));
    const target={decisions:{hours:{valeurs:[{score:78,preuves}]}}};
    for(const [fact_index,note] of [60,70].entries()){
        const html=factScore(target,"hours",{document:11,fact_index,indicative:{score:40}},0);
        assert.match(html,new RegExp("Confiance "+note+"/100"));
        assert.doesNotMatch(html,/40\/100|78\/100/);
    }
    assert.match(factScore(target,"hours",{document:"W1",confidence:65},1),/65\/100/);
    assert.match(factScore(null,"hours",{indicative:{score:0}},0),/0\/100/);
});

test("G275 précise que la preuve de 2026 est reconduite en 2027 ou remplacée",()=>{
    const past={source:{ref:"D275",validite:"2026",reconduction:"2027"},score:77};
    const option={score:77,preuves:[past]};
    const target={decisions:{seasonal:{action:"conserver",implicite:true,valeurs:[option]}}};
    assert.match(sourceScores(target,"seasonal",["D275"]),/77\/100 · Reconduite en 2027/);
    option.preuves=[{source:{ref:"D276"},score:80}];
    option.remplacees=[past];
    assert.match(sourceScores(target,"seasonal",["D275"]),/Archive · hors calcul/);
});

test("les tarifs et les calendriers transposés affichent leur provenance",()=>{
    for(const key of ["charge","pricing","seasonal"]){
        const proof={source:{ref:"D431",reconduction:"2027"},score:72};
        const target={decisions:{[key]:{action:"ajouter",valeurs:[{preuves:[proof]}]}}};
        assert.match(sourceScores(target,key,["D431"]),/72\/100.*2027/);
        assert.match(factScore(null,key,{confidence:72,reconduction:"2027"},0),/72\/100.*2027/);
    }
});

test("G285 distingue le calendrier archivé de la preuve OSM active",()=>{
    const option={score:55,preuves:[{source:{ref:"way:337064987"},score:55}],
        archives:[{source:{ref:"D285"},score:77}]};
    const target={decisions:{seasonal:{action:"conserver",implicite:true,valeurs:[option]}}};
    assert.match(sourceScores(target,"seasonal",["D285"]),/Archive · hors calcul/);
    assert.match(sourceScores(target,"seasonal",["way:337064987"]),/55\/100/);
    assert.doesNotMatch(decisionButton(target,"seasonal"),/77\/100|arbitrer/);
});

test("un montant facultatif est une indication sans arbitrage",()=>{
    const target={decisions:{charge:{action:"sans_preuve",valeurs:[],facultatif:true,
        motif:"Montant facultatif, à compléter si disponible"}}};
    const output=decisionButton(target,"charge");
    assert.match(output,/Montant facultatif/);
    assert.doesNotMatch(output,/button|arbitrer/);
});

test("scores distincts pour VSF et Discovery, sans note inventée",()=>{
    const record={vsf:{name:70,website:null,existence:550},utilisateur:true,
        retenus:{name:{valeur:"<nouveau>",score:85,action:"modifier"}}};
    const output=confidenceLine(record,"name");
    assert.match(output,/VSF · 70\/100 · utilisateur/);
    assert.match(output,/Discovery · 85\/100 · &lt;nouveau&gt;/);
    assert.equal(confidenceLine(record,"charge"),"");
    assert.match(confidenceLine(record,"website"),/non noté/);
    assert.match(confidenceLine(record,"existence"),/550<\/small>/);
    assert.equal(confidenceLine(undefined,"category"),"");
});

const proof={url:"https://example.org/aire",field:"name",value:"Parking",date:"2026-01-01"};
test("les champs attribués se distinguent de l’origine supposée",()=>{
    const record={vsf:{name:55,website:70,charge:55,description:null},defaut:"osm",
        origines:{website:["user"],name:["osm"],description:["other"]}};
    assert.match(confidenceLine(record,"name"),/55\/100 · OSM/);
    assert.match(confidenceLine(record,"website"),/70\/100 · utilisateur/);
    assert.match(confidenceLine(record,"charge"),/55\/100 · origine supposée · OSM/);
    assert.match(confidenceLine(record,"description"),/non noté · source externe/);
});
const record={id:"spot-7",kind:"spot",vsf:7,name:"Parking",state:"known",groups:[168],city:"Lanloup",
    decisions:{},aliases:["web-abc-spot"],proofs:[proof]};

test("l’ouverture implicite conserve un champ vide et une preuve consultable",()=>{
    const hours={action:"conserver",implicite:true,actuel:null,proposition:null,
        motif:"Aucune restriction à préciser. Le champ reste vide.",
        valeurs:[{valeur:"24 h/24",score:55,detail:{},preuves:[]}]};
    const target={nature:"spot",id:7,decisions:{hours}};
    const button=decisionButton(target,"hours");
    assert.match(button,/Confirmation implicite/);
    assert.doesNotMatch(button,/Ajouter|Modifier|À arbitrer/);
    const detail=decisionDetails([target],"hours",{},()=>"",{date_moteur:"2026-12-31",date_osm:"2026-12-31"});
    assert.match(detail,/VSF · Non renseigné/);
    assert.match(detail,/champ reste vide/);
    assert.match(detail,/24 h\/24/);
    const item={kind:"spot",action:"edit",point:{id:7},g:{info:{groupe:168}},facts:[],tags:{}};
    integrate([item],[{...record,decisions:{hours},proofs:[{...proof,field:"hours",value:"24 h/24"}]}]);
    assert.equal(item.facts[0].tag,"confirm");
    assert.deepEqual(item.tags,{confirm:1});
});

test("une fiche historique et son ancienne adresse web partagent le même tableau",()=>{
    const item={kind:"spot",action:"edit",point:{id:7},g:{info:{groupe:168}},facts:[],tags:{}};
    const entries=[item];
    const byId=integrate(entries,[record]);
    assert.equal(entries.length,1);
    assert.equal(byId.get("web-abc-spot"),item);
    assert.equal(item.facts[0].document,item.sources[0].id);
    assert.equal(item.facts[0].short,true);
});

test("une découverte garde ses preuves et les liens vers ses équipements séparés",()=>{
    const spot={...record,id:"web-abc-spot",state:"review",vsf:null,aliases:[],groups:[]};
    const service={...spot,id:"web-abc-water",kind:"service",type:"water",name:"Eau",parent:spot.id,
        proofs:[{...proof,field:"category",value:"Eau"}]};
    const entries=[];
    const byId=integrate(entries,[spot,service]);
    assert.equal(entries.length,2);
    assert.equal(byId.get(spot.id).children[0],byId.get(service.id));
    assert.equal(byId.get(service.id).owner,byId.get(spot.id));
    assert.deepEqual(byId.get(spot.id).facts.map(x=>x.documentaire),["Parking"]);
});

test("un service voisin ne reçoit pas les observations d'un autre groupe",()=>{
    const item={kind:"service",action:"edit",point:{id:7},g:{info:{groupe:16}},facts:[],tags:{}};
    const known={...record,id:"service-7",kind:"service",type:"water",aliases:[],parent:record.id};
    const entries=[item];
    const byId=integrate(entries,[record,known]);
    assert.equal(item.facts.length,0);
    assert.equal(byId.get("service-7").owner,byId.get("spot-7"));
    assert.notEqual(byId.get("service-7"),item);
});

test("un camping ne rattache pas automatiquement ses services au parking voisin",()=>{
    const dt={uuid:"abc",fields:{name:"Camping du bois",category:"Camping"}};
    const entries=[];
    integrate(entries,[],{records:[{dt,host:{id:5,type:"Parking"},proposals:{water:{}}}]});
    assert.equal(entries[0].record.parent,null);
    assert.equal(entries[0].record.state,"review");
    assert.equal(entries[0].facts[0].tag,"declared");
});

test("une source DATAtourisme rattachée ne crée pas une deuxième proposition",()=>{
    const uuid="abcd1234-0000-0000-0000-000000000000";
    const source={...proof,url:"/api/vsf/datatourisme/"+uuid};
    const proposal={dt:{uuid,fields:{name:"Parking"}},commune:"Lanloup",proposals:{spot:{}}};
    const entries=[];
    const byId=integrate(entries,[{...record,proofs:[source]}],{records:[proposal]});
    assert.equal(entries.length,1);
    assert.equal(byId.get("dt-"+uuid+"-spot"),entries[0]);
});
